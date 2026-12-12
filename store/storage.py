"""Persistent media storage backed by Cloudinary for serverless deployments."""

from io import BytesIO
import posixpath
import uuid
from urllib.request import urlopen

import cloudinary
import cloudinary.uploader
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import File
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class CloudinaryMediaStorage(Storage):
    """Store Django ImageField uploads in Cloudinary instead of local disk.

    The storage keeps only Cloudinary public IDs in the database, so existing
    ImageField columns do not need a schema migration.
    """

    def __init__(self, base_folder="pisithstore"):
        self.base_folder = base_folder

    def _configure(self):
        cloudinary_url = getattr(settings, "CLOUDINARY_URL", "")
        if not cloudinary_url:
            raise ImproperlyConfigured(
                "CLOUDINARY_URL must be configured before uploading media on Vercel."
            )
        cloudinary.config(cloudinary_url=cloudinary_url, secure=True)

    def _save(self, name, content):
        self._configure()

        normalized_name = name.replace("\\", "/")
        directory = posixpath.dirname(normalized_name).strip("/")
        folder = "/".join(part for part in (self.base_folder, directory) if part)

        # A random public ID prevents collisions, even when Telegram sends the
        # same file more than once. Django's ContentFile has a .name by save().
        # Cloudinary requires a filename on in-memory streams (such as
        # ContentFile objects downloaded from Telegram).
        content.name = posixpath.basename(normalized_name) or f"{uuid.uuid4().hex}.jpg"
        try:
            content.seek(0)
        except (AttributeError, OSError):
            pass

        public_id = f"{folder}/{uuid.uuid4().hex}"
        result = cloudinary.uploader.upload(
            content,
            public_id=public_id,
            resource_type="image",
            overwrite=False,
            unique_filename=False,
        )
        return result["public_id"]

    def _open(self, name, mode="rb"):
        if mode not in ("rb", "r"):
            raise ValueError("Cloudinary media is read-only through this storage.")
        url = self.url(name)
        with urlopen(url, timeout=30) as response:
            return File(BytesIO(response.read()), name=name)

    def exists(self, name):
        # _save() always creates a random Cloudinary public ID, so there is no
        # need to make an extra remote API request to check for collisions.
        return False

    def url(self, name):
        if not name:
            return ""
        if name.startswith(("https://", "http://")):
            return name
        self._configure()
        return cloudinary.CloudinaryImage(name).build_url(secure=True)

    def delete(self, name):
        if not name or name.startswith(("https://", "http://")):
            return
        self._configure()
        cloudinary.uploader.destroy(name, resource_type="image", invalidate=True)

    def path(self, name):
        raise NotImplementedError(
            "Cloudinary files do not have a local filesystem path. Use .url or .open()."
        )
