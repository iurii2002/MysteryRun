import logging
from django.http import HttpResponseForbidden
from django.core.exceptions import DisallowedHost
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)


def get_client_ip(request):
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0]
    else:
        ip = request.META.get('REMOTE_ADDR')
    return ip


class SecurityMiddleware(MiddlewareMixin):
    """
    Middleware for blocking suspicious requests
    """

    SUSPICIOUS_PATHS = [
        'wp-admin', 'wordpress', 'wp-content', 'wp-includes',
        '.php', '.asp', '.aspx', 'phpmyadmin', 'admin.php',
        '.git', '.env', 'config.php', 'setup.php',
        'install.php', 'xmlrpc.php', 'wp-login.php'
    ]

    SUSPICIOUS_USER_AGENTS = [
        'sqlmap', 'nmap', 'nikto', 'dirbuster', 'gobuster',
        'whatweb', 'curl', 'wget', 'python-requests'
    ]

    def process_request(self, request):
        path = request.path.lower()
        user_agent = request.META.get('HTTP_USER_AGENT', '').lower()

        for suspicious_path in self.SUSPICIOUS_PATHS:
            if suspicious_path in path:
                logger.warning(
                    f"Blocked suspicious request: {request.path} "
                    f"from {get_client_ip(request)} "
                    f"UA: {request.META.get('HTTP_USER_AGENT', 'Unknown')}"
                )
                return HttpResponseForbidden("Access denied")

        for suspicious_ua in self.SUSPICIOUS_USER_AGENTS:
            if suspicious_ua in user_agent:
                logger.warning(f"Blocked suspicious User-Agent: {user_agent}")
                return HttpResponseForbidden("Access denied")

        return None


class DisallowedHostMiddleware(MiddlewareMixin):
    """
    Middleware for handling DisallowedHost
    """

    def process_exception(self, request, exception):
        if isinstance(exception, DisallowedHost):
            host = request.META.get('HTTP_HOST', 'unknown')
            user_agent = request.META.get('HTTP_USER_AGENT', 'unknown')
            remote_addr = get_client_ip(request)

            logger.warning(
                f"Disallowed host access attempt: {host} "
                f"from {remote_addr} "
                f"User-Agent: {user_agent[:100]}..."
            )

            return HttpResponseBadRequest("Bad Request")

        return None
