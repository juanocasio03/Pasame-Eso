import os
import smtplib
from email.message import EmailMessage


def send_email(to_address: str, subject: str, body: str) -> bool:
    #Sends an email. If mail settings are missing, prints it to the terminal instead (dev mode)
    server = os.environ.get("MAIL_SERVER")
    username = os.environ.get("MAIL_USERNAME")
    password = os.environ.get("MAIL_PASSWORD")

    if not (server and username and password):
        print("\n===== EMAIL (dev mode, not actually sent) =====")
        print(f"To: {to_address}\nSubject: {subject}\n\n{body}")
        print("===== END EMAIL =====\n", flush=True)
        return True

    msg = EmailMessage()
    msg["From"] = os.environ.get("MAIL_SENDER", username)
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(server, int(os.environ.get("MAIL_PORT", "587")), timeout=10) as smtp:
            smtp.starttls()
            smtp.login(username, password)
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as error:
        #Never crash the request because of email; just report it
        print(f"Email to {to_address} failed: {error}", flush=True)
        return False


def notify_post_removed(owner: dict, reason: str) -> bool:
    #Tell a user that a moderator removed their post, and why
    subject = f'PasameEso: your post "{owner["title"]}" was removed'
    body = (
        f"Hi {owner['username']},\n\n"
        f"A moderator removed your post \"{owner['title']}\" ({owner['course_code']}) from PasameEso.\n\n"
        f"Reason:\n{reason}\n\n"
        "If you think this was a mistake, please contact a moderator.\n\n"
        "- The PasameEso team\n"
    )
    return send_email(owner["email"], subject, body)

def send_password_reset(user, link: str, minutes: int) -> bool:
    #Email a user the link to choose a new password
    subject = "PasameEso: reset your password"
    body = (
        f"Hi {user['username']},\n\n"
        "We received a request to reset your PasameEso password. "
        "Open this link to choose a new one:\n\n"
        f"{link}\n\n"
        f"The link expires in {minutes} minutes and can only be used once.\n"
        "If you didn't ask for this, ignore this email. Your password won't change.\n\n"
        "- The PasameEso team\n"
    )
    return send_email(user["email"], subject, body)   
