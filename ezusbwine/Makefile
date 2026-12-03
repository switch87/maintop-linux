# Builds ezusbwine.sys, an x86_64 PE kernel driver for Wine, with mingw-w64
# and Wine's own DDK headers and import libraries.
#
# The Wine paths are searched in the usual places of the major distributions.
# If the search fails, point make at them yourself:
#
#   make WINE_INCLUDE=/usr/include/wine/wine WINE_LIBDIR=/usr/lib/wine/x86_64-windows
#
# WINE_INCLUDE is the directory that contains windows/ and msvcrt/,
# WINE_LIBDIR the directory that contains libntoskrnl.a and libusbd.a.

CC := x86_64-w64-mingw32-gcc

WINE_INCLUDE ?= $(patsubst %/windows/ddk/wdm.h,%,$(firstword $(wildcard \
    /usr/include/wine/wine/windows/ddk/wdm.h \
    /usr/include/wine/windows/ddk/wdm.h \
    /usr/local/include/wine/windows/ddk/wdm.h \
    /usr/include/wine-*/wine/windows/ddk/wdm.h)))

WINE_LIBDIR ?= $(patsubst %/libntoskrnl.a,%,$(firstword $(wildcard \
    /usr/lib/x86_64-linux-gnu/wine/x86_64-windows/libntoskrnl.a \
    /usr/lib/wine/x86_64-windows/libntoskrnl.a \
    /usr/lib64/wine/x86_64-windows/libntoskrnl.a \
    /usr/local/lib/wine/x86_64-windows/libntoskrnl.a \
    /usr/lib/wine-*/wine/x86_64-windows/libntoskrnl.a)))

CFLAGS  = -O2 -g0 -Wall -Wno-unknown-pragmas -ffreestanding -fno-builtin -fno-stack-protector \
          -mno-stack-arg-probe -nostdinc -isystem $(shell $(CC) -print-file-name=include) \
          -I$(WINE_INCLUDE)/msvcrt -I$(WINE_INCLUDE)/windows -D_WIN32_WINNT=0x0601
LDFLAGS = -nostdlib -shared -Wl,--subsystem,native -Wl,--entry,DriverEntry \
          -Wl,--dynamicbase -Wl,--file-alignment,0x200 -Wl,--section-alignment,0x1000
LIBS    = -L$(WINE_LIBDIR) -lntoskrnl -lusbd -lntdll -lgcc

all: ezusbwine.sys

ezusbwine.sys: ezusbwine.c
	@test -n "$(WINE_INCLUDE)" || { echo "Wine headers not found: install your distribution's Wine development package or set WINE_INCLUDE=..." >&2; exit 1; }
	@test -n "$(WINE_LIBDIR)" || { echo "Wine import libraries (libntoskrnl.a) not found: set WINE_LIBDIR=..." >&2; exit 1; }
	@command -v $(CC) >/dev/null || { echo "$(CC) not found: install mingw-w64 (x86_64)" >&2; exit 1; }
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $< $(LIBS)

clean:
	rm -f ezusbwine.sys

.PHONY: all clean
