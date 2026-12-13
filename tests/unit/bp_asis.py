import ctypes, sys
sys.path.insert(0, '.'); sys.path.insert(0, '../..')
from fwtypes import Firmware
sys.path.insert(0, '../../tools')
from v2bench import Decoder, encode_frame
lib = ctypes.CDLL('/tmp/opencode/libbp.so')
lib.test_cdc_reset(True)
fw = Firmware(lib)
lib.v2_test_reset_all()
ctx, ctx_ptr = fw.new_context()
ctx.uid = 0xD0F85E68
ctx.lora = lib.test_new_lora()
f = encode_frame(1, 1, bytes([0]))
lib.v2_usb_rx(ctx_ptr, f, len(f))
out = ctypes.create_string_buffer(512); lib.test_cdc_read(out, 512)
for i in range(16):
    payload = bytes([i]) * 24
    f = encode_frame(1, 10+i, bytes([1]))
    lib.v2_usb_rx(ctx_ptr, f, len(f))
    lib.v2_send_evt(4, payload, 24)
out2 = bytearray()
for _ in range(80):
    chunk = (ctypes.c_char * 256)()
    got = lib.test_cdc_read(chunk, 256)
    out2.extend(chunk[:got])
    lib.v2_flush()
print('drained', len(out2))
