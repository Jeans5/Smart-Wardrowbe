from app.custom.module import CustomModule
from app.custom.modules import product_photo

# The one place where a feature is switched on: add its MODULE here.
MODULES: tuple[CustomModule, ...] = (product_photo.MODULE,)
