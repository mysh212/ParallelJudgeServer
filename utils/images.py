import warnings

from PIL import Image

# Formats of Pillow and the suffix we store them with. MPO are JPEG files of some cameras, the JPEG plugin opens them.
IMAGE_FORMATS = {"GIF": ".gif", "JPEG": ".jpg", "MPO": ".jpg", "BMP": ".bmp", "PNG": ".png"}


def image_suffix(file):
    """
    :return: the suffix that belongs to the content of the file, None if it is not an image we accept
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            file.seek(0)
            # verify closes a file only if it has opened it
            with Image.open(file, formats=["GIF", "JPEG", "BMP", "PNG"]) as image:
                suffix = IMAGE_FORMATS.get(image.format)
                image.verify()
        return suffix
    # Pillow raises many different exceptions for broken files
    except Exception:
        return None
    finally:
        file.seek(0)
