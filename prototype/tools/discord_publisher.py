"""WSGI application factory for the Discord OAuth publisher."""

import json
import os

from imperium.discord_install import (
    DiscordSetupPublisher,
    discord_interaction_receiver,
    discord_publisher_connection,
    review_discord_publisher,
)


def create_app(environ=None, *, connect=None, interaction_session=None):
    """Load deployment settings once and construct the publisher routes."""
    settings = os.environ if environ is None else environ
    application_id = settings.get('IMPERIUM_DISCORD_APPLICATION_ID')
    publisher = review_discord_publisher({
        'origin': settings.get('IMPERIUM_DISCORD_PUBLISHER_ORIGIN'),
        'callback_path': settings.get('IMPERIUM_DISCORD_CALLBACK_PATH'),
    }, application_id)
    path = publisher['callback_path']
    redirect = publisher['origin'] + path
    secret = settings.get('IMPERIUM_DISCORD_CLIENT_SECRET')

    def connection():
        return discord_publisher_connection(application_id, redirect, client_secret=secret, connect=connect)

    connection()  # Reject incomplete configuration before accepting requests.
    publisher_app = DiscordSetupPublisher(connection, path, interaction_session=interaction_session)
    if interaction_session is None:
        return publisher_app
    if path in ('/discord/interactions', '/discord/install/receipt', '/discord/install/begin', '/discord/install/cancel'):
        raise ValueError('Discord interaction and OAuth paths must differ')
    interaction_app = discord_interaction_receiver(interaction_session, application_id)

    def dispatch(request, start_response):
        path = request.get('PATH_INFO')
        if path == '/discord/interactions':
            return interaction_app(request, start_response)
        if path in ('/discord/install/receipt', '/discord/install/cancel'):
            status, result = '404 Not Found', {'phase': 'receipt-unavailable'}
            if (request.get('REQUEST_METHOD') == 'POST' and not request.get('QUERY_STRING')
                    and request.get('CONTENT_LENGTH') in ('', '0', None)
                    and not request.get('HTTP_TRANSFER_ENCODING')):
                authorization = request.get('HTTP_AUTHORIZATION', '')
                if authorization.startswith('Bearer '):
                    receipt = authorization.removeprefix('Bearer ')
                    if path == '/discord/install/cancel':
                        evidence = {'phase': 'canceled'} if interaction_session.cancel_receipt(receipt) else None
                    else:
                        evidence = interaction_session.redeem(receipt, report_pending=True)
                    if evidence is not None:
                        result = evidence
                        status = '202 Accepted' if evidence == {'phase': 'pending'} else '200 OK'
            raw = json.dumps(result, separators=(',', ':')).encode('ascii')
            start_response(status, [('Content-Type', 'application/json'),
                                    ('Content-Length', str(len(raw))), ('Cache-Control', 'no-store')])
            return [raw]
        return publisher_app(request, start_response)

    return dispatch
