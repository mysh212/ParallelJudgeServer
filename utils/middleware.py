from urllib.parse import urlsplit

from django.core.exceptions import DisallowedHost
from django.middleware.csrf import CsrfViewMiddleware as DjangoCsrfViewMiddleware

from options.options import SysOptions


class CsrfViewMiddleware(DjangoCsrfViewMiddleware):
    """
    Since version 4.0 Django compares the Origin header with the address it was called with. TLS ends at nginx or at a
    proxy in front of it, so Django does not know about https and would refuse every POST request there.
    The CSRF token is still checked after this.
    """
    def _origin_verified(self, request):
        if super()._origin_verified(request):
            return True
        origin = request.META["HTTP_ORIGIN"]
        try:
            if origin == f"https://{request.get_host()}":
                return True
        except DisallowedHost:
            pass
        # a proxy may have changed the Host header, but the administrator has configured the public address
        url = urlsplit(SysOptions.website_base_url)
        return bool(url.netloc) and origin == f"{url.scheme}://{url.netloc}".lower()
