import board
import framebufferio
import rgbmatrix


def build_display(width=64, height=32, bit_depth=6):
    # Pin assignments match the MatrixPortal S3's onboard HUB75 connector
    # (board.MTX_* aliases) — TODO: verify against real hardware on arrival.
    matrix = rgbmatrix.RGBMatrix(
        width=width,
        height=height,
        bit_depth=bit_depth,
        rgb_pins=[
            board.MTX_R1, board.MTX_G1, board.MTX_B1,
            board.MTX_R2, board.MTX_G2, board.MTX_B2,
        ],
        addr_pins=[board.MTX_ADDRA, board.MTX_ADDRB, board.MTX_ADDRC, board.MTX_ADDRD],
        clock_pin=board.MTX_CLK,
        latch_pin=board.MTX_LAT,
        output_enable_pin=board.MTX_OE,
        tile=1,
        serpentine=True,
        doublebuffer=True,
    )
    return framebufferio.FramebufferDisplay(matrix, auto_refresh=False)
