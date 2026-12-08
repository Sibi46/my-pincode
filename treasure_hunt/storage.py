import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class SelfieStorage(FileSystemStorage):
    def __init__(self):
        # Windows uses inherited ACLs; POSIX deployment retains owner-only modes.
        super().__init__(file_permissions_mode=0o600, directory_permissions_mode=0o700 if os.name != 'nt' else None)

    @property
    def location(self):
        return str(settings.TREASURE_HUNT_PRIVATE_ROOT)

    @property
    def base_location(self):
        return self.location

    def url(self, name):
        raise ValueError('Treasure Hunt selfies require authenticated access.')
