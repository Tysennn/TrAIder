# TrAIder email PIN setup

In the connected Supabase project go to **Authentication → Providers → Email**.
Enable Email sign-in, new user sign-ups and email confirmation. Do not disable
confirmation to work around email delivery restrictions.

Under **Authentication → Email Templates**, edit **Confirm signup**, **Magic Link**
and **Reset Password**. Put the following in the email body (with a suitable
subject for each template) so the recipient receives a PIN rather than a link:

```html
<p>Your TrAIder verification PIN is:</p>
<p><strong>{{ .Token }}</strong></p>
<p>Enter this PIN only in TrAIder. If you did not request it, ignore this email.</p>
```

Keep Supabase's OTP rate limits enabled. The UI also waits 60 seconds between
resends on the PIN screen. Set a short email OTP expiry in the Email provider
settings and keep the PIN length at the default six digits.

The built-in sender is for development: it only delivers to authorized project
team addresses and is limited to two emails per hour across the project.
For public signups, configure **Authentication → SMTP Settings** with your
chosen sender and verify delivery before launch. No Twilio or Brevo credentials
are required by the app.

If **Send email PIN** fails, check **Logs → Auth** in the Supabase Dashboard
at the time of the request:

| Auth error | What to check |
| --- | --- |
| `email_address_not_authorized` | The built-in sender can only send to addresses on the Supabase project team. Test with one of those addresses, or configure custom SMTP for other recipients. |
| `over_email_send_rate_limit` | Wait for the sender's quota to reset. Sign-up, recovery, and resend requests share the same built-in quota. |
| `unexpected_failure` or an SMTP error | Check the custom SMTP sender, credentials, and email templates. |

Adding `{{ .Token }}` changes what the email contains; it does not bypass a
recipient restriction or send limit.

Test an unused authorized email: request a PIN, verify it, finish the name and
password screens, sign out and sign in with that password. Test PIN sign-in
with the same account and confirm it skips account setup. Test reset after the
send limit allows another email. The website's user session does not change
the Payload Admin session.
