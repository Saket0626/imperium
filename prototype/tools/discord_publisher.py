"""WSGI application factory for the Discord OAuth publisher."""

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
    publisher_app = DiscordSetupPublisher(connection, path)
    if interaction_session is None:
        return publisher_app
    if path == '/discord/interactions':
        raise ValueError('Discord interaction and OAuth paths must differ')
    interaction_app = discord_interaction_receiver(interaction_session, application_id)

    def dispatch(request, start_response):
        if request.get('PATH_INFO') == '/discord/interactions':
            return interaction_app(request, start_response)
        return publisher_app(request, start_response)

    return dispatch
