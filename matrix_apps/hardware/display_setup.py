import board
import displayio
import framebufferio
import rgbmatrix


def build_display(width=64, height=32, bit_depth=6):
    """Builds the HUB75 matrix display on the MatrixPortal S3 pins.

    Releases any existing displays first. The returned FramebufferDisplay has
    auto_refresh=False, so the caller must call refresh() to show a frame.
    """
    # A display left over from a previous run (a crash and reload) still holds the
    # matrix pins, so creating another fails with "Too many display busses".
    displayio.release_displays()
    # Pin assignments match the MatrixPortal S3's onboard HUB75 connector
    # (board.MTX_* aliases) — TODO: verify against real hardware on arrival.
    matrix = rgbmatrix.RGBMatrix(
        width=width,
        height=height,
        bit_depth=bit_depth,
        rgb_pins=[
            board.MTX_R1,
            board.MTX_G1,
            board.MTX_B1,
            board.MTX_R2,
            board.MTX_G2,
            board.MTX_B2,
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
