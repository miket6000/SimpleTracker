CC ?= cc
BUILD_DIR := build
LIB := $(BUILD_DIR)/libsimpletracker_test.so

FIRMWARE := ../../firmware
INC := -Istubs -I$(FIRMWARE)/Core/Inc -I$(FIRMWARE)/USB_DEVICE/App -I$(FIRMWARE)/USB_DEVICE/Target

# USB_H is defined up front so the firmware's CubeMX usb.h is skipped; the
# host-side declarations are force-included instead.
CFLAGS := -std=c11 -D_POSIX_C_SOURCE=200809L -DUNIT_TEST -DTEST_BUILD -DUSB_H -include stddef.h -include stubs/usb.h -g -O0 -fPIC -Wall -Wextra $(INC)
LDFLAGS := -shared

SOURCES := \
	fakes.c \
	$(FIRMWARE)/Core/Src/command.c \
	$(FIRMWARE)/Core/Src/commands.c \
	$(FIRMWARE)/Core/Src/event.c \
	$(FIRMWARE)/Core/Src/event_gps.c \
	$(FIRMWARE)/Core/Src/event_lora_rx.c \
	$(FIRMWARE)/Core/Src/event_lora_tx.c \
	$(FIRMWARE)/Core/Src/filesystem.c \
	$(FIRMWARE)/Core/Src/gps.c \
	$(FIRMWARE)/Core/Src/led_sequences.c \
	$(FIRMWARE)/Core/Src/lora_arbitration.c \
	$(FIRMWARE)/Core/Src/lora_discovery.c \
	$(FIRMWARE)/Core/Src/setting.c \
	$(FIRMWARE)/Core/Src/task.c \
	$(FIRMWARE)/Core/Src/task_lora_rx.c \
	$(FIRMWARE)/Core/Src/uid.c \
	$(FIRMWARE)/Core/Src/usb.c

OBJECTS := $(patsubst %.c,$(BUILD_DIR)/%.o,$(notdir $(SOURCES)))
VPATH := $(sort $(dir $(SOURCES)))

.PHONY: all clean

all: $(LIB)

$(LIB): $(OBJECTS) | $(BUILD_DIR)
	$(CC) $(LDFLAGS) -o $@ $(OBJECTS)

$(BUILD_DIR)/%.o: %.c | $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR):
	mkdir -p $@

clean:
	rm -rf $(BUILD_DIR)
