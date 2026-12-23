import { Fragment } from "react";

/** Visual only: these choose where text may wrap. They never change the text itself. */

/** A formatted date and time that may break before the time, and nowhere else. */
export function DateTimeText({ text }: { text: string }) {
  const parts = /^(.*\S) (\d{1,2}:\d{2}.*)$/.exec(text);
  if (!parts) return <span className="sp-nowrap">{text}</span>;
  return (
    <>
      <span className="sp-nowrap">{parts[1]}</span> <span className="sp-nowrap">{parts[2]}</span>
    </>
  );
}

/** An email address that may break before the @, and nowhere in the domain. Copies unchanged. */
export function EmailText({ email }: { email: string }) {
  const at = email.lastIndexOf("@");
  if (at <= 0) return <span className="sp-email">{email}</span>;
  return (
    <span className="sp-email">
      {email.slice(0, at)}
      <wbr />
      {email.slice(at)}
    </span>
  );
}

/** An audit action such as auth.login.failed. On phones a line may end after a dot. */
export function ActionText({ action }: { action: string }) {
  return (
    <span className="sp-mono-code">
      {action.split(".").map((part, index) => (
        <Fragment key={index}>
          {index > 0 && <>.<wbr /></>}
          {part}
        </Fragment>
      ))}
    </span>
  );
}

/** A sentence in which document numbers such as SAR-20261223-6C3C07 stay on one line. */
export function TextWithCodes({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\s+)/).map((part, index) =>
        /^(?=.*\d)\w+(-\w+)+\W*$/.test(part) && part.length <= 24 ? (
          <span key={index} className="sp-nowrap">{part}</span>
        ) : (
          part
        )
      )}
    </>
  );
}

/** Totals in several currencies, joined by " · ". A line may end between them, never inside an amount. */
export function AmountsText({ text }: { text: string }) {
  return (
    <>
      {text.split(/( · )/).map((part, index) => (index % 2 ? part : <span key={index} className="sp-nowrap">{part}</span>))}
    </>
  );
}
