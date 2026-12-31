import os
import smtplib
import ssl
import unittest
from unittest.mock import patch
import founder_email_recovery as mail


class Transport(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,IVEPLAY_SMTP_HOST="smtp.gmail.com",IVEPLAY_SMTP_USER="test@example.invalid",
                       IVEPLAY_SMTP_PASSWORD="fake test only mock",IVEPLAY_SMTP_FROM="test@example.invalid")
        env.start()
        self.addCleanup(env.stop)

    def test_starttls_before_login(self):
        with patch.object(smtplib,"SMTP_SSL",side_effect=ConnectionRefusedError()),patch.object(smtplib,"SMTP") as plain:
            plain.return_value.esmtp_features={}
            server=mail.smtp_session()
            self.assertEqual(plain.call_args.args[1],587)
            self.assertEqual([m[0] for m in server.method_calls],["starttls","ehlo_or_helo_if_needed","login"])
            self.assertTrue(server.starttls.call_args.kwargs["context"].check_hostname)
            server.login.assert_called_once_with("test@example.invalid","faketestonlymock")

    def test_tls_failure_never_sends_credentials(self):
        with patch.object(smtplib,"SMTP_SSL",side_effect=TimeoutError()),patch.object(smtplib,"SMTP") as plain:
            plain.return_value.starttls.side_effect=smtplib.SMTPNotSupportedError("no TLS")
            with self.assertRaises(smtplib.SMTPNotSupportedError):
                mail.smtp_session()
            plain.return_value.login.assert_not_called()

    def test_no_resend_on_auth_or_delivery_error(self):
        with patch.object(smtplib,"SMTP_SSL") as secure,patch.object(smtplib,"SMTP") as plain:
            secure.return_value.login.side_effect=smtplib.SMTPAuthenticationError(535,b"rejected")
            with self.assertRaises(smtplib.SMTPAuthenticationError):
                mail.smtp_session()
            secure.return_value.login.side_effect=None
            server=secure.return_value.__enter__.return_value
            server.send_message.side_effect=TimeoutError()
            with self.assertRaises(TimeoutError):
                mail.deliver("user@example.invalid","dummy","reset")
            server.send_message.assert_called_once()
            plain.assert_not_called()

    def test_gmail_plain_rejection_does_not_retry_or_log_credentials(self):
        with patch.object(smtplib,"SMTP_SSL") as secure,patch.object(smtplib,"SMTP") as plain:
            server=secure.return_value
            server.esmtp_features={"auth":" LOGIN PLAIN"}
            server.auth.side_effect=smtplib.SMTPAuthenticationError(535,b"private")
            with self.assertLogs("iveplay.panel_mail",level="WARNING") as trace:
                with self.assertRaises(smtplib.SMTPAuthenticationError):
                    mail.smtp_session()
            self.assertIn("smtp=535",trace.output[0])
            self.assertNotIn("private",trace.output[0])
            server.login.assert_not_called()
            plain.assert_not_called()

    def test_disconnect_before_acceptance_switches_to_tls(self):
        with patch.object(smtplib,"SMTP_SSL") as secure,patch.object(smtplib,"SMTP") as plain:
            secure.return_value.ehlo_or_helo_if_needed.side_effect=smtplib.SMTPServerDisconnected()
            self.assertIs(mail.smtp_session(),plain.return_value)
            plain.return_value.starttls.assert_called_once()
            secure.return_value.login.assert_not_called()
