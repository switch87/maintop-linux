/*
 * ezusbwine.sys - Wine replacement for ezusbdrv.sys (Cypress EZ-USB generic driver)
 *
 * Copyright (C) 2026 Gert Pellin
 * SPDX-License-Identifier: LGPL-2.1-or-later
 *
 * Purpose: let MainTop 5.3 (aPrinter.dll -> xhgi.dll) and the head calibration
 * tool talk to the "aPRINTER" main board (USB 2408:0003) of Chinese XP600
 * eco-solvent printers under Wine, without Windows.
 *
 * What this driver does:
 *  - it is a function driver on top of the PDO that wineusb.sys (libusb)
 *    creates for the device;
 *  - it registers GUID_DEVINTERFACE_USB_DEVICE, because that is how the tools
 *    find the device (SetupDiGetClassDevs + strstr "vid_2408"/"pid_0003").
 *    On real Windows the USB hub driver does that; wineusb.sys does not;
 *  - it translates the EZ-USB IOCTLs into URBs;
 *  - it logs all traffic to C:\ezusbwine\ (text log + binary capture).
 *
 * IOCTLs actually used (verified in the disassembly of xhgi.dll and the
 * calibration tool): BULK_WRITE (pipe 0), BULK_READ (pipe 2, 128 bytes),
 * GET_STRING_DESCRIPTOR and RESET. The others are implemented for completeness.
 *
 * This library is free software; you can redistribute it and/or modify it
 * under the terms of the GNU Lesser General Public License as published by
 * the Free Software Foundation; either version 2.1 of the License, or (at
 * your option) any later version. See the LICENSE file.
 */

#include <stdarg.h>
#include <stddef.h>

#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winbase.h"
#include "winternl.h"
#include "winioctl.h"
#include "ddk/wdm.h"
#include "ddk/usb.h"
#include "ddk/usbdlib.h"
#include "ddk/usbioctl.h"

int __cdecl _vsnprintf(char *buf, size_t len, const char *fmt, va_list args);
int WINAPIV _snprintf(char *buf, size_t len, const char *fmt, ...);
void WINAPI ExSystemTimeToLocalTime(LARGE_INTEGER *system_time, LARGE_INTEGER *local_time);

#ifndef ARRAY_SIZE
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#endif

/* {A5DCBF10-6530-11D2-901F-00C04FB951ED} */
static const GUID guid_devinterface_usb_device =
    {0xa5dcbf10, 0x6530, 0x11d2, {0x90, 0x1f, 0x00, 0xc0, 0x4f, 0xb9, 0x51, 0xed}};

/* EZ-USB IOCTLs, as in Cypress' ezusbsys.h */
#define EZ_IOCTL(i, m) CTL_CODE(FILE_DEVICE_UNKNOWN, 0x800 + (i), (m), FILE_ANY_ACCESS)
#define IOCTL_EZUSB_GET_PIPE_INFO           EZ_IOCTL(0,  METHOD_BUFFERED)    /* 0x222000 */
#define IOCTL_EZUSB_GET_DEVICE_DESCRIPTOR   EZ_IOCTL(1,  METHOD_BUFFERED)    /* 0x222004 */
#define IOCTL_EZUSB_GET_CONFIG_DESCRIPTOR   EZ_IOCTL(2,  METHOD_BUFFERED)    /* 0x222008 */
#define IOCTL_EZUSB_BULK_OR_INT_WRITE       EZ_IOCTL(3,  METHOD_IN_DIRECT)   /* 0x22200d */
#define IOCTL_EZUSB_BULK_OR_INT_READ        EZ_IOCTL(4,  METHOD_OUT_DIRECT)  /* 0x222012 */
#define IOCTL_EZUSB_RESET                   EZ_IOCTL(12, METHOD_IN_DIRECT)   /* 0x222031 */
#define IOCTL_EZUSB_RESETPIPE               EZ_IOCTL(13, METHOD_IN_DIRECT)   /* 0x222035 */
#define IOCTL_EZUSB_ABORTPIPE               EZ_IOCTL(15, METHOD_IN_DIRECT)   /* 0x22203d */
#define IOCTL_EZUSB_GET_STRING_DESCRIPTOR   EZ_IOCTL(17, METHOD_BUFFERED)    /* 0x222044 */
#define IOCTL_EZUSB_BULK_READ               EZ_IOCTL(19, METHOD_OUT_DIRECT)  /* 0x22204e */
#define IOCTL_EZUSB_BULK_WRITE              EZ_IOCTL(20, METHOD_IN_DIRECT)   /* 0x222051 */

#define MAX_PIPES        16
#define WRITE_CHUNK      (1024 * 1024)   /* multiple of 512: no short packets in the middle of a stream */
#define READ_TIMEOUT_MS  10000
#define WRITE_TIMEOUT_MS 60000
#define CTRL_TIMEOUT_MS  5000
#define CANCEL_GRACE_MS  5000
#define HEXDUMP_BYTES    64

struct pipe_info
{
    USBD_PIPE_HANDLE handle;
    UCHAR endpoint;
    UCHAR type;
    USHORT max_packet;
};

struct ext
{
    DEVICE_OBJECT *self;
    DEVICE_OBJECT *lower;
    DEVICE_OBJECT *pdo;
    UNICODE_STRING link;
    BOOL started;
    USB_DEVICE_DESCRIPTOR device_desc;
    USB_CONFIGURATION_DESCRIPTOR *config;
    ULONG config_len;
    ULONG pipe_count;
    struct pipe_info pipes[MAX_PIPES];
};

/* One USB request. It lives on the heap so that a stuck transfer can be
 * deliberately "abandoned" without a late completion writing into freed
 * memory. */
struct xfer
{
    KEVENT event;
    IRP *irp;
    URB *urb;
    URB urb_storage;
    ULONG size;
    UCHAR buffer[1];
};

/* ------------------------------------------------------------------ */
/* Logging                                                              */
/* ------------------------------------------------------------------ */

static HANDLE log_handle, cap_handle;
static LONG seq_counter;

struct cap_record
{
    char magic[4];          /* "EZC1" */
    ULONG seq;
    LONGLONG time;          /* 100 ns units since 1601, UTC */
    ULONG ioctl;
    ULONG pipe;             /* pipe index, 0xffffffff if n/a */
    ULONG endpoint;
    ULONG requested;
    ULONG actual;           /* number of data bytes after this header */
    LONG status;
};

static void put_num(WCHAR **p, ULONG value, int digits)
{
    WCHAR *end = *p + digits;
    while (digits--) { (*p)[digits] = L'0' + value % 10; value /= 10; }
    *p = end;
}

static HANDLE open_path(const WCHAR *path, BOOL directory)
{
    UNICODE_STRING name;
    OBJECT_ATTRIBUTES attr;
    IO_STATUS_BLOCK io;
    HANDLE handle = NULL;
    NTSTATUS status;

    RtlInitUnicodeString(&name, path);
    InitializeObjectAttributes(&attr, &name, OBJ_CASE_INSENSITIVE, NULL, NULL);
    if (directory)
        status = ZwCreateFile(&handle, FILE_LIST_DIRECTORY | SYNCHRONIZE, &attr, &io, NULL,
                              FILE_ATTRIBUTE_DIRECTORY, FILE_SHARE_READ | FILE_SHARE_WRITE, FILE_OPEN_IF,
                              FILE_DIRECTORY_FILE | FILE_SYNCHRONOUS_IO_NONALERT, NULL, 0);
    else
        status = ZwCreateFile(&handle, FILE_APPEND_DATA | SYNCHRONIZE, &attr, &io, NULL,
                              FILE_ATTRIBUTE_NORMAL, FILE_SHARE_READ, FILE_OPEN_IF,
                              FILE_NON_DIRECTORY_FILE | FILE_SYNCHRONOUS_IO_NONALERT, NULL, 0);
    return NT_SUCCESS(status) ? handle : NULL;
}

static void write_handle(HANDLE handle, const void *data, ULONG len)
{
    IO_STATUS_BLOCK io;
    if (handle && len) ZwWriteFile(handle, NULL, NULL, NULL, &io, (void *)data, len, NULL, NULL);
}

static void open_logs(void)
{
    HANDLE dir;

    if ((dir = open_path(L"\\??\\C:\\ezusbwine", TRUE))) ZwClose(dir);
    log_handle = open_path(L"\\??\\C:\\ezusbwine\\ezusbwine.log", FALSE);
}

/* Create the capture file on the first traffic only, so that a Wine start
 * without printer activity does not leave an empty file behind. */
static void open_capture(void)
{
    WCHAR path[64], *p;
    LARGE_INTEGER now, local;
    TIME_FIELDS tf;
    static const WCHAR prefix[] = L"\\??\\C:\\ezusbwine\\capture_";
    static BOOL tried;

    if (tried) return;
    tried = TRUE;
    KeQuerySystemTime(&now);
    ExSystemTimeToLocalTime(&now, &local);
    RtlTimeToTimeFields(&local, &tf);
    memcpy(path, prefix, sizeof(prefix));
    p = path + ARRAY_SIZE(prefix) - 1;
    put_num(&p, tf.Year, 4); put_num(&p, tf.Month, 2); put_num(&p, tf.Day, 2);
    *p++ = L'_';
    put_num(&p, tf.Hour, 2); put_num(&p, tf.Minute, 2); put_num(&p, tf.Second, 2);
    memcpy(p, L".bin", 5 * sizeof(WCHAR));
    cap_handle = open_path(path, FALSE);
}

static void WINAPIV log_line(const char *fmt, ...)
{
    char buf[1024];
    LARGE_INTEGER now, local;
    TIME_FIELDS tf;
    va_list args;
    int len;

    if (!log_handle) return;
    KeQuerySystemTime(&now);
    ExSystemTimeToLocalTime(&now, &local);
    RtlTimeToTimeFields(&local, &tf);
    len = _snprintf(buf, sizeof(buf), "%02u:%02u:%02u.%03u ", tf.Hour, tf.Minute, tf.Second, tf.Milliseconds);
    va_start(args, fmt);
    len += _vsnprintf(buf + len, sizeof(buf) - len - 2, fmt, args);
    va_end(args);
    if (len < 0 || len > (int)sizeof(buf) - 2) len = sizeof(buf) - 2;
    buf[len++] = '\r';
    buf[len++] = '\n';
    write_handle(log_handle, buf, len);
}

static void hex_line(char *out, size_t out_len, const UCHAR *data, ULONG len)
{
    static const char hex[] = "0123456789abcdef";
    ULONG i, n = len < HEXDUMP_BYTES ? len : HEXDUMP_BYTES;
    size_t pos = 0;

    for (i = 0; i < n && pos + 4 < out_len; i++)
    {
        out[pos++] = hex[data[i] >> 4];
        out[pos++] = hex[data[i] & 15];
        if (i + 1 < n) out[pos++] = ' ';
    }
    if (n < len && pos + 4 < out_len) { out[pos++] = ' '; out[pos++] = '.'; out[pos++] = '.'; out[pos++] = '.'; }
    out[pos] = 0;
}

static void capture(ULONG seq, ULONG ioctl, ULONG pipe, ULONG endpoint, ULONG requested,
                    const UCHAR *data, ULONG actual, NTSTATUS status)
{
    struct cap_record *rec;
    LARGE_INTEGER now;
    ULONG size = sizeof(*rec) + actual;

    open_capture();
    if (!cap_handle) return;
    if (!(rec = ExAllocatePool(NonPagedPool, size))) return;
    memcpy(rec->magic, "EZC1", 4);
    KeQuerySystemTime(&now);
    rec->seq = seq;
    rec->time = now.QuadPart;
    rec->ioctl = ioctl;
    rec->pipe = pipe;
    rec->endpoint = endpoint;
    rec->requested = requested;
    rec->actual = actual;
    rec->status = status;
    if (actual) memcpy(rec + 1, data, actual);
    write_handle(cap_handle, rec, size);
    ExFreePool(rec);
}

/* ------------------------------------------------------------------ */
/* URBs to wineusb.sys                                                 */
/* ------------------------------------------------------------------ */

static struct xfer *xfer_alloc(ULONG size)
{
    struct xfer *x = ExAllocatePool(NonPagedPool, sizeof(struct xfer) + size);
    if (!x) return NULL;
    memset(x, 0, offsetof(struct xfer, buffer));
    KeInitializeEvent(&x->event, NotificationEvent, FALSE);
    x->urb = &x->urb_storage;
    x->size = size;
    return x;
}

static NTSTATUS WINAPI xfer_complete(DEVICE_OBJECT *device, IRP *irp, void *context)
{
    struct xfer *x = context;
    KeSetEvent(&x->event, IO_NO_INCREMENT, FALSE);
    return STATUS_MORE_PROCESSING_REQUIRED;   /* the IRP stays ours, we free it */
}

/* Submits x->urb. If *abandoned == TRUE the caller must NOT touch or free x
 * any more (a late completion may still write into it). */
static NTSTATUS xfer_submit(struct ext *ext, struct xfer *x, ULONG timeout_ms, BOOL *abandoned)
{
    IO_STACK_LOCATION *stack;
    LARGE_INTEGER timeout;
    NTSTATUS status;

    *abandoned = FALSE;
    if (!(x->irp = IoAllocateIrp(ext->lower->StackSize, FALSE))) return STATUS_NO_MEMORY;

    x->irp->IoStatus.Status = STATUS_NOT_SUPPORTED;
    stack = IoGetNextIrpStackLocation(x->irp);
    stack->MajorFunction = IRP_MJ_INTERNAL_DEVICE_CONTROL;
    stack->Parameters.DeviceIoControl.IoControlCode = IOCTL_INTERNAL_USB_SUBMIT_URB;
    stack->Parameters.Others.Argument1 = x->urb;
    IoSetCompletionRoutine(x->irp, xfer_complete, x, TRUE, TRUE, TRUE);

    IoCallDriver(ext->lower, x->irp);

    timeout.QuadPart = -10000LL * timeout_ms;
    if (KeWaitForSingleObject(&x->event, Executive, KernelMode, FALSE, &timeout) == STATUS_TIMEOUT)
    {
        log_line("  ! timeout after %u ms, cancelling transfer", timeout_ms);
        IoCancelIrp(x->irp);
        timeout.QuadPart = -10000LL * CANCEL_GRACE_MS;
        if (KeWaitForSingleObject(&x->event, Executive, KernelMode, FALSE, &timeout) == STATUS_TIMEOUT)
        {
            log_line("  ! cancel failed, abandoning transfer");
            *abandoned = TRUE;
            return STATUS_IO_TIMEOUT;
        }
        status = STATUS_IO_TIMEOUT;
    }
    else status = x->irp->IoStatus.Status;

    IoFreeIrp(x->irp);
    x->irp = NULL;
    return status;
}

static NTSTATUS get_descriptor(struct ext *ext, UCHAR type, UCHAR index, USHORT lang,
                               void *out, ULONG len, ULONG *got)
{
    struct _URB_CONTROL_DESCRIPTOR_REQUEST *req;
    struct xfer *x;
    BOOL abandoned;
    NTSTATUS status;

    *got = 0;
    if (!(x = xfer_alloc(len))) return STATUS_NO_MEMORY;
    req = &x->urb->UrbControlDescriptorRequest;
    req->Hdr.Length = sizeof(*req);
    req->Hdr.Function = URB_FUNCTION_GET_DESCRIPTOR_FROM_DEVICE;
    req->TransferBufferLength = len;
    req->TransferBuffer = x->buffer;
    req->Index = index;
    req->DescriptorType = type;
    req->LanguageId = lang;

    status = xfer_submit(ext, x, CTRL_TIMEOUT_MS, &abandoned);
    if (abandoned) return status;
    if (NT_SUCCESS(status))
    {
        *got = req->TransferBufferLength <= len ? req->TransferBufferLength : len;
        memcpy(out, x->buffer, *got);
    }
    ExFreePool(x);
    return status;
}

static NTSTATUS bulk_chunk(struct ext *ext, ULONG pipe, BOOL in, UCHAR *data, ULONG len,
                           ULONG timeout_ms, ULONG *got)
{
    struct _URB_BULK_OR_INTERRUPT_TRANSFER *req;
    struct xfer *x;
    BOOL abandoned;
    NTSTATUS status;

    *got = 0;
    if (!(x = xfer_alloc(len))) return STATUS_NO_MEMORY;
    if (!in && len) memcpy(x->buffer, data, len);

    req = &x->urb->UrbBulkOrInterruptTransfer;
    req->Hdr.Length = sizeof(*req);
    req->Hdr.Function = URB_FUNCTION_BULK_OR_INTERRUPT_TRANSFER;
    req->PipeHandle = ext->pipes[pipe].handle;
    req->TransferFlags = (in ? USBD_TRANSFER_DIRECTION_IN : 0) | USBD_SHORT_TRANSFER_OK;
    req->TransferBufferLength = len;
    req->TransferBuffer = len ? x->buffer : NULL;

    status = xfer_submit(ext, x, timeout_ms, &abandoned);
    if (abandoned) return status;
    *got = req->TransferBufferLength <= len ? req->TransferBufferLength : len;
    if (!NT_SUCCESS(status) && status != STATUS_IO_TIMEOUT) *got = 0;
    if (in && *got) memcpy(data, x->buffer, *got);
    ExFreePool(x);
    return status;
}

static NTSTATUS pipe_request(struct ext *ext, ULONG pipe, USHORT function)
{
    struct _URB_PIPE_REQUEST *req;
    struct xfer *x;
    BOOL abandoned;
    NTSTATUS status;

    if (!(x = xfer_alloc(0))) return STATUS_NO_MEMORY;
    req = &x->urb->UrbPipeRequest;
    req->Hdr.Length = sizeof(*req);
    req->Hdr.Function = function;
    req->PipeHandle = ext->pipes[pipe].handle;
    status = xfer_submit(ext, x, CTRL_TIMEOUT_MS, &abandoned);
    if (!abandoned) ExFreePool(x);
    return status;
}

/* ------------------------------------------------------------------ */
/* Device start: read descriptors and select the configuration        */
/* ------------------------------------------------------------------ */

static NTSTATUS start_device(struct ext *ext)
{
    USB_CONFIGURATION_DESCRIPTOR header;
    USB_INTERFACE_DESCRIPTOR *iface_desc;
    USBD_INTERFACE_LIST_ENTRY list[2];
    USBD_INTERFACE_INFORMATION *iface;
    struct xfer *x;
    BOOL abandoned;
    NTSTATUS status;
    ULONG got, i;

    status = get_descriptor(ext, USB_DEVICE_DESCRIPTOR_TYPE, 0, 0, &ext->device_desc, sizeof(ext->device_desc), &got);
    if (!NT_SUCCESS(status)) { log_line("device descriptor failed: %#x", status); return status; }
    log_line("device %04x:%04x, bcdDevice %04x, %u configuration(s)", ext->device_desc.idVendor,
             ext->device_desc.idProduct, ext->device_desc.bcdDevice, ext->device_desc.bNumConfigurations);

    status = get_descriptor(ext, USB_CONFIGURATION_DESCRIPTOR_TYPE, 0, 0, &header, sizeof(header), &got);
    if (!NT_SUCCESS(status) || got < sizeof(header))
    { log_line("config descriptor (header) failed: %#x", status); return NT_SUCCESS(status) ? STATUS_UNSUCCESSFUL : status; }

    ext->config_len = header.wTotalLength;
    if (!(ext->config = ExAllocatePool(NonPagedPool, ext->config_len))) return STATUS_NO_MEMORY;
    status = get_descriptor(ext, USB_CONFIGURATION_DESCRIPTOR_TYPE, 0, 0, ext->config, ext->config_len, &got);
    if (!NT_SUCCESS(status)) { log_line("config descriptor failed: %#x", status); return status; }

    if (!(iface_desc = USBD_ParseConfigurationDescriptorEx(ext->config, ext->config, -1, -1, -1, -1, -1)))
    { log_line("no interface in config descriptor"); return STATUS_UNSUCCESSFUL; }

    list[0].InterfaceDescriptor = iface_desc;
    list[0].Interface = NULL;
    list[1].InterfaceDescriptor = NULL;
    list[1].Interface = NULL;

    if (!(x = xfer_alloc(0))) return STATUS_NO_MEMORY;
    if (!(x->urb = USBD_CreateConfigurationRequestEx(ext->config, list))) { ExFreePool(x); return STATUS_NO_MEMORY; }

    status = xfer_submit(ext, x, CTRL_TIMEOUT_MS, &abandoned);
    if (abandoned) return status;
    if (!NT_SUCCESS(status))
    {
        log_line("select configuration failed: %#x", status);
        ExFreePool(x->urb);
        ExFreePool(x);
        return status;
    }

    iface = &x->urb->UrbSelectConfiguration.Interface;
    ext->pipe_count = iface->NumberOfPipes < MAX_PIPES ? iface->NumberOfPipes : MAX_PIPES;
    for (i = 0; i < ext->pipe_count; i++)
    {
        ext->pipes[i].handle = iface->Pipes[i].PipeHandle;
        ext->pipes[i].endpoint = iface->Pipes[i].EndpointAddress;
        ext->pipes[i].type = iface->Pipes[i].PipeType;
        ext->pipes[i].max_packet = iface->Pipes[i].MaximumPacketSize;
        log_line("pipe %u: endpoint %#04x %s, type %u, max %u bytes", i, ext->pipes[i].endpoint,
                 (ext->pipes[i].endpoint & 0x80) ? "IN " : "OUT", ext->pipes[i].type, ext->pipes[i].max_packet);
    }
    ExFreePool(x->urb);
    ExFreePool(x);
    return STATUS_SUCCESS;
}

/* ------------------------------------------------------------------ */
/* IRP handling                                                         */
/* ------------------------------------------------------------------ */

static NTSTATUS complete(IRP *irp, NTSTATUS status, ULONG_PTR info)
{
    irp->IoStatus.Status = status;
    irp->IoStatus.Information = info;
    IoCompleteRequest(irp, IO_NO_INCREMENT);
    return status;
}

static NTSTATUS bulk_ioctl(struct ext *ext, IRP *irp, ULONG code, BOOL in, ULONG in_len, ULONG out_len, ULONG_PTR *info)
{
    ULONG pipe, offset = 0, seq, got;
    UCHAR *data = NULL;
    NTSTATUS status = STATUS_SUCCESS;
    char hex[HEXDUMP_BYTES * 3 + 8];

    if (in_len < sizeof(ULONG) || !irp->AssociatedIrp.SystemBuffer) return STATUS_INVALID_PARAMETER;
    pipe = *(ULONG *)irp->AssociatedIrp.SystemBuffer;
    if (pipe >= ext->pipe_count) { log_line("%s: invalid pipe %u", in ? "READ" : "WRITE", pipe); return STATUS_INVALID_PARAMETER; }
    if (out_len)
    {
        if (!irp->MdlAddress || !(data = MmGetSystemAddressForMdlSafe(irp->MdlAddress, NormalPagePriority)))
            return STATUS_INSUFFICIENT_RESOURCES;
    }

    do
    {
        ULONG len = out_len - offset;
        if (!in && len > WRITE_CHUNK) len = WRITE_CHUNK;

        seq = InterlockedIncrement(&seq_counter);
        status = bulk_chunk(ext, pipe, in, data ? data + offset : NULL, len,
                            in ? READ_TIMEOUT_MS : WRITE_TIMEOUT_MS, &got);
        hex_line(hex, sizeof(hex), data ? data + offset : NULL, got);
        log_line("#%u %s pipe %u ep %#04x: %u/%u bytes, status %#x%s%s", seq, in ? "READ " : "WRITE",
                 pipe, ext->pipes[pipe].endpoint, got, len, status, got ? " | " : "", hex);
        capture(seq, code, pipe, ext->pipes[pipe].endpoint, len, data ? data + offset : NULL, got, status);
        offset += got;
        if (!NT_SUCCESS(status) || got < len) break;
    } while (offset < out_len);

    *info = offset;
    return status;
}

static NTSTATUS WINAPI dispatch_ioctl(DEVICE_OBJECT *device, IRP *irp)
{
    struct ext *ext = device->DeviceExtension;
    IO_STACK_LOCATION *stack = IoGetCurrentIrpStackLocation(irp);
    ULONG code = stack->Parameters.DeviceIoControl.IoControlCode;
    ULONG in_len = stack->Parameters.DeviceIoControl.InputBufferLength;
    ULONG out_len = stack->Parameters.DeviceIoControl.OutputBufferLength;
    UCHAR *sysbuf = irp->AssociatedIrp.SystemBuffer;
    ULONG_PTR info = 0;
    NTSTATUS status;
    ULONG got, seq;
    char hex[HEXDUMP_BYTES * 3 + 8];

    if (!ext->started) return complete(irp, STATUS_DEVICE_NOT_READY, 0);

    switch (code)
    {
    case IOCTL_EZUSB_BULK_WRITE:
    case IOCTL_EZUSB_BULK_OR_INT_WRITE:
        status = bulk_ioctl(ext, irp, code, FALSE, in_len, out_len, &info);
        break;

    case IOCTL_EZUSB_BULK_READ:
    case IOCTL_EZUSB_BULK_OR_INT_READ:
        status = bulk_ioctl(ext, irp, code, TRUE, in_len, out_len, &info);
        break;

    case IOCTL_EZUSB_GET_STRING_DESCRIPTOR:
    {
        /* input: UCHAR Index (the tools send only 2 bytes, so no language ID) */
        UCHAR index = (in_len >= 1 && sysbuf) ? sysbuf[0] : 0;
        if (!sysbuf || !out_len) { status = STATUS_INVALID_PARAMETER; break; }
        seq = InterlockedIncrement(&seq_counter);
        status = get_descriptor(ext, USB_STRING_DESCRIPTOR_TYPE, index, index ? 0x0409 : 0, sysbuf, out_len, &got);
        info = got;
        hex_line(hex, sizeof(hex), sysbuf, got);
        log_line("#%u STRING_DESCRIPTOR index %u: %u bytes, status %#x | %s", seq, index, got, status, hex);
        capture(seq, code, ~0u, 0, out_len, sysbuf, got, status);
        break;
    }

    case IOCTL_EZUSB_GET_DEVICE_DESCRIPTOR:
        got = out_len < sizeof(ext->device_desc) ? out_len : sizeof(ext->device_desc);
        if (!sysbuf) { status = STATUS_INVALID_PARAMETER; break; }
        memcpy(sysbuf, &ext->device_desc, got);
        info = got;
        status = STATUS_SUCCESS;
        log_line("GET_DEVICE_DESCRIPTOR: %u bytes", got);
        break;

    case IOCTL_EZUSB_GET_CONFIG_DESCRIPTOR:
        got = out_len < ext->config_len ? out_len : ext->config_len;
        if (!sysbuf) { status = STATUS_INVALID_PARAMETER; break; }
        memcpy(sysbuf, ext->config, got);
        info = got;
        status = STATUS_SUCCESS;
        log_line("GET_CONFIG_DESCRIPTOR: %u bytes", got);
        break;

    case IOCTL_EZUSB_RESET:
        /* Original: resets the parent port. The tools call this when they
         * connect; a port reset is not needed with libusb, so this is a no-op. */
        seq = InterlockedIncrement(&seq_counter);
        log_line("#%u RESET (ignored)", seq);
        capture(seq, code, ~0u, 0, 0, NULL, 0, STATUS_SUCCESS);
        status = STATUS_SUCCESS;
        break;

    case IOCTL_EZUSB_RESETPIPE:
    case IOCTL_EZUSB_ABORTPIPE:
    {
        ULONG pipe;
        if (in_len < sizeof(ULONG) || !sysbuf) { status = STATUS_INVALID_PARAMETER; break; }
        pipe = *(ULONG *)sysbuf;
        if (pipe >= ext->pipe_count) { status = STATUS_INVALID_PARAMETER; break; }
        status = pipe_request(ext, pipe, code == IOCTL_EZUSB_ABORTPIPE ? URB_FUNCTION_ABORT_PIPE
                                                                       : URB_FUNCTION_SYNC_RESET_PIPE_AND_CLEAR_STALL);
        log_line("%s pipe %u: status %#x", code == IOCTL_EZUSB_ABORTPIPE ? "ABORTPIPE" : "RESETPIPE", pipe, status);
        break;
    }

    default:
        log_line("unknown IOCTL %#x (in %u, out %u) rejected", code, in_len, out_len);
        status = STATUS_INVALID_DEVICE_REQUEST;
        break;
    }

    return complete(irp, status, info);
}

static NTSTATUS WINAPI dispatch_create_close(DEVICE_OBJECT *device, IRP *irp)
{
    IO_STACK_LOCATION *stack = IoGetCurrentIrpStackLocation(irp);
    if (stack->MajorFunction == IRP_MJ_CREATE) log_line("device opened");
    else if (stack->MajorFunction == IRP_MJ_CLOSE) log_line("device closed");
    return complete(irp, STATUS_SUCCESS, 0);
}

static NTSTATUS WINAPI sync_complete(DEVICE_OBJECT *device, IRP *irp, void *context)
{
    KeSetEvent(context, IO_NO_INCREMENT, FALSE);
    return STATUS_MORE_PROCESSING_REQUIRED;
}

static NTSTATUS forward_sync(DEVICE_OBJECT *lower, IRP *irp)
{
    KEVENT event;
    NTSTATUS status;

    KeInitializeEvent(&event, NotificationEvent, FALSE);
    IoCopyCurrentIrpStackLocationToNext(irp);
    IoSetCompletionRoutine(irp, sync_complete, &event, TRUE, TRUE, TRUE);
    status = IoCallDriver(lower, irp);
    if (status == STATUS_PENDING)
    {
        KeWaitForSingleObject(&event, Executive, KernelMode, FALSE, NULL);
        status = irp->IoStatus.Status;
    }
    return status;
}

static NTSTATUS WINAPI dispatch_pnp(DEVICE_OBJECT *device, IRP *irp)
{
    struct ext *ext = device->DeviceExtension;
    IO_STACK_LOCATION *stack = IoGetCurrentIrpStackLocation(irp);
    DEVICE_OBJECT *lower = ext->lower;
    NTSTATUS status;

    switch (stack->MinorFunction)
    {
    case IRP_MN_START_DEVICE:
        status = forward_sync(lower, irp);
        if (NT_SUCCESS(status)) status = start_device(ext);
        if (NT_SUCCESS(status))
        {
            ext->started = TRUE;
            status = IoSetDeviceInterfaceState(&ext->link, TRUE);
            log_line("started, interface %s: %#x", NT_SUCCESS(status) ? "enabled" : "NOT enabled", status);
            status = STATUS_SUCCESS;
        }
        else log_line("start failed: %#x", status);
        return complete(irp, status, 0);

    case IRP_MN_SURPRISE_REMOVAL:
        log_line("device unplugged");
        ext->started = FALSE;
        IoSetDeviceInterfaceState(&ext->link, FALSE);
        irp->IoStatus.Status = STATUS_SUCCESS;
        IoSkipCurrentIrpStackLocation(irp);
        return IoCallDriver(lower, irp);

    case IRP_MN_REMOVE_DEVICE:
        log_line("device removed");
        if (ext->started) IoSetDeviceInterfaceState(&ext->link, FALSE);
        ext->started = FALSE;
        irp->IoStatus.Status = STATUS_SUCCESS;
        IoSkipCurrentIrpStackLocation(irp);
        status = IoCallDriver(lower, irp);
        IoDetachDevice(lower);
        if (ext->config) ExFreePool(ext->config);
        RtlFreeUnicodeString(&ext->link);
        IoDeleteDevice(device);
        return status;

    default:
        IoSkipCurrentIrpStackLocation(irp);
        return IoCallDriver(lower, irp);
    }
}

static NTSTATUS WINAPI add_device(DRIVER_OBJECT *driver, DEVICE_OBJECT *pdo)
{
    DEVICE_OBJECT *device;
    struct ext *ext;
    NTSTATUS status;

    status = IoCreateDevice(driver, sizeof(*ext), NULL, FILE_DEVICE_UNKNOWN, FILE_DEVICE_SECURE_OPEN, FALSE, &device);
    if (!NT_SUCCESS(status)) { log_line("IoCreateDevice failed: %#x", status); return status; }

    ext = device->DeviceExtension;
    memset(ext, 0, sizeof(*ext));
    ext->self = device;
    ext->pdo = pdo;
    ext->lower = IoAttachDeviceToDeviceStack(device, pdo);

    status = IoRegisterDeviceInterface(pdo, &guid_devinterface_usb_device, NULL, &ext->link);
    if (NT_SUCCESS(status))
        log_line("interface registered: %.*S", ext->link.Length / sizeof(WCHAR), ext->link.Buffer);
    else
        log_line("IoRegisterDeviceInterface failed: %#x", status);

    device->Flags &= ~DO_DEVICE_INITIALIZING;
    return STATUS_SUCCESS;
}

static void WINAPI driver_unload(DRIVER_OBJECT *driver)
{
    log_line("driver unloaded");
    if (log_handle) ZwClose(log_handle);
    if (cap_handle) ZwClose(cap_handle);
    log_handle = cap_handle = NULL;
}

NTSTATUS WINAPI DriverEntry(DRIVER_OBJECT *driver, UNICODE_STRING *path)
{
    open_logs();
    log_line("ezusbwine loaded (EZ-USB bridge for Wine)");

    driver->DriverExtension->AddDevice = add_device;
    driver->DriverUnload = driver_unload;
    driver->MajorFunction[IRP_MJ_PNP] = dispatch_pnp;
    driver->MajorFunction[IRP_MJ_CREATE] = dispatch_create_close;
    driver->MajorFunction[IRP_MJ_CLOSE] = dispatch_create_close;
    driver->MajorFunction[IRP_MJ_CLEANUP] = dispatch_create_close;
    driver->MajorFunction[IRP_MJ_DEVICE_CONTROL] = dispatch_ioctl;
    return STATUS_SUCCESS;
}
