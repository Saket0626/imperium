"""WSGI application factory for the Discord OAuth publisher."""

import os

from imperium.discord_install import (
    DiscordSetupPublisher,
    discord_publisher_connection,
    review_discord_publisher,
)


def create_app(environ=None, *, connect=None):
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
    return DiscordSetupPublisher(connection, path)
