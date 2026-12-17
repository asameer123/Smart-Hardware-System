"""Strict image upload validation (type, size, real format, dimensions)."""
import os

from .errors import ServiceError

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_DIMENSION = 6000
MIN_DIMENSION = 50
ALLOWED_FORMATS = {'JPEG', 'PNG', 'WEBP'}
ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_CONTENT_TYPES = {'image/jpeg', 'image/jpg', 'image/png', 'image/webp'}


def validate_image_upload(file):
    """Validate an uploaded image file and rewind it. Raises ServiceError."""
    if file is None:
        raise ServiceError('INVALID_IMAGE', 'No image file was provided.')
    size = getattr(file, 'size', 0) or 0
    if size == 0:
        raise ServiceError('INVALID_IMAGE', 'The uploaded image is empty.')
    if size > MAX_IMAGE_BYTES:
        raise ServiceError('INVALID_IMAGE', 'Image must be 5 MB or smaller.')

    name = getattr(file, 'name', '') or ''
    ext = os.path.splitext(name)[1].lower()
    if ext and ext not in ALLOWED_EXTENSIONS:
        raise ServiceError('INVALID_IMAGE', 'Only JPG, PNG and WEBP images are allowed.')
    content_type = (getattr(file, 'content_type', '') or '').lower()
    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
        raise ServiceError('INVALID_IMAGE', 'Only JPG, PNG and WEBP images are allowed.')

    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow is required by ImageField
        raise ServiceError('INVALID_IMAGE', 'Image processing is unavailable.')

    try:
        image = Image.open(file)
        image_format = (image.format or '').upper()
        width, height = image.size
        image.verify()
    except Exception:
        raise ServiceError('INVALID_IMAGE', 'File is not a valid image.')
    finally:
        try:
            file.seek(0)
        except Exception:
            pass

    if image_format not in ALLOWED_FORMATS:
        raise ServiceError('INVALID_IMAGE', 'Only JPG, PNG and WEBP images are allowed.')
    if width < MIN_DIMENSION or height < MIN_DIMENSION:
        raise ServiceError('INVALID_IMAGE', f'Image must be at least {MIN_DIMENSION}x{MIN_DIMENSION} pixels.')
    if width > MAX_DIMENSION or height > MAX_DIMENSION:
        raise ServiceError('INVALID_IMAGE', f'Image dimensions must not exceed {MAX_DIMENSION}x{MAX_DIMENSION} pixels.')
    return file
