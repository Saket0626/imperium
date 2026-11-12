"""Validate the Discord user-install destination and authority."""
import unittest
from urllib.parse import parse_qs, urlsplit

from imperium.discord_install import user_install_url


class DiscordInstallTests(unittest.TestCase):
    def test_install_is_bound_to_the_reviewed_application_and_user_context(self):
        target = urlsplit(user_install_url('123456789012345678'))
        self.assertEqual((target.scheme, target.netloc, target.path, target.fragment),
                         ('https', 'discord.com', '/oauth2/authorize', ''))
        self.assertEqual(parse_qs(target.query), {
            'client_id': ['123456789012345678'],
            'integration_type': ['1'],
            'scope': ['applications.commands'],
        })

    def test_refuses_malformed_publisher_ids(self):
        for value in (None, 123456789012345678, '123456789012345678&scope=bot',
                      '000000000000000000', '18446744073709551616'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                user_install_url(value)
