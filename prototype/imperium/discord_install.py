"""Build the reviewed Discord user-app install URL for a publisher application."""
import re
from urllib.parse import urlencode


def user_install_url(application_id):
    """Request command installation for the user's account."""
    if (type(application_id) is not str or not re.fullmatch('[1-9][0-9]{16,19}', application_id)
            or int(application_id) >= 2**64):
        raise ValueError('Discord publisher application ID')
    return 'https://discord.com/oauth2/authorize?' + urlencode({
        'client_id': application_id,
        'integration_type': '1',
        'scope': 'applications.commands',
    })
