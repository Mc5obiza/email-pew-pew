import { useState } from "react";

import { plural } from "../api";
import AttachResumeToggle from "./AttachResumeToggle";
import ClaimList from "./ClaimList";

export default function EmailPanel({
  subject,
  onSubjectChange,
  recipientEmail,
  onRecipientEmailChange,
  body,
  onBodyChange,
  tone,
  onRevise,
  revising,
  reviseError,
  review,
  checking,
  onCheckClaims,
  isDuplicate,
  onRegenerate,
  generating,
  resumeFile,
  attachResume,
  onAttachResumeChange,
  onSend,
  gmailStatus,
  gmailEmail,
  gmailMessage,
  gmailMessageType,
  sendStatus,
  onConnectGmail,
  onDisconnectGmail
}) {
  const busy = generating || checking || Boolean(revising) || sendStatus === "sending";
  const isDemo = gmailStatus === "demo";
  const [copied, setCopied] = useState("");
  const reviewIsStale = Boolean(review) && review.body !== body;
  const reviseActions = [
    ["improve", "Improve wording"],
    ["concise", "Make concise"],
    ["tone", `Adapt tone: ${tone}`]
  ];

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(`${subject}\n\n${body}`);
      setCopied(body);
    } catch {
      setCopied("");
    }
  };

  return (
    <section className="panel panel-large">
      <div className="panel-header">
        <h2>Email draft</h2>
        <span className="badge">Step 2</span>
      </div>

      <div className="field">
        <label htmlFor="recipient-email">To</label>
        <input
          id="recipient-email"
          type="email"
          placeholder="recipient@example.com"
          value={recipientEmail}
          onChange={(event) => onRecipientEmailChange(event.target.value)}
        />
      </div>

      <div className="field">
        <label htmlFor="email-subject">Subject</label>
        <input
          id="email-subject"
          type="text"
          placeholder="Subject line"
          value={subject}
          readOnly={busy}
          onChange={(event) => onSubjectChange(event.target.value)}
        />
      </div>

      <div className="editor-toolbar">
        {reviseActions.map(([action, label]) => (
          <button
            key={action}
            className="ghost"
            type="button"
            onClick={() => onRevise(action)}
            disabled={busy || !body.trim()}
          >
            {revising === action ? "Working..." : label}
          </button>
        ))}
      </div>
      {reviseError ? <p className="message error" role="alert">{reviseError}</p> : null}

      <textarea
        className="editor"
        aria-label="Email body"
        value={body}
        readOnly={busy}
        onChange={(event) => onBodyChange(event.target.value)}
      />

      <section className="claim-check" aria-live="polite">
        <div className="claim-check-header">
          <h3>Claim check</h3>
          <button
            className="ghost"
            type="button"
            onClick={onCheckClaims}
            disabled={busy || !body.trim() || (Boolean(review) && !reviewIsStale)}
          >
            {checking ? "Checking..." : reviewIsStale ? "Check again" : "Check claims"}
          </button>
        </div>
        {!review ? (
          <p className="hint">
            Every sentence about you is compared with your resume before you send it.
          </p>
        ) : reviewIsStale ? (
          <p className="message warning">
            The draft changed since the last check. Check again to see which claims are proven.
          </p>
        ) : (
          <>
            {review.rewrites ? (
              <p className="hint">
                The first draft had problems, so the AI tried {plural(review.rewrites, "rewrite")}{" "}
                and kept the best version.
              </p>
            ) : null}
            <ClaimList claims={review.claims} />
          </>
        )}
      </section>

      {isDemo ? null : (
        <AttachResumeToggle
          resumeFile={resumeFile}
          checked={attachResume}
          onChange={onAttachResumeChange}
        />
      )}

      <div className="actions">
        <button className="ghost" type="button" onClick={onRegenerate} disabled={busy}>
          {generating ? "Generating..." : "Regenerate"}
        </button>
        {isDemo ? (
          <button
            className="primary"
            type="button"
            onClick={handleCopy}
            disabled={busy || !body.trim()}
          >
            {copied && copied === body ? "Copied" : "Copy email"}
          </button>
        ) : (
          <button
            className="primary"
            type="button"
            onClick={() => onSend(isDuplicate)}
            disabled={busy || gmailStatus !== "connected"}
          >
            {sendStatus === "sending"
              ? "Sending..."
              : isDuplicate
                ? "Send anyway"
                : "Send with Gmail"}
          </button>
        )}
      </div>

      {isDemo ? (
        <p className="hint">
          Sending is switched off in this demo. Run the app yourself to send from your own Gmail
          account.
        </p>
      ) : (
        <>
          <div className="gmail-connection" aria-live="polite">
            <div>
              <strong>
                {gmailStatus === "loading"
                  ? "Checking Gmail connection..."
                  : gmailStatus === "connected"
                    ? `Connected as ${gmailEmail}`
                    : gmailStatus === "connecting"
                      ? "Opening Google authorization..."
                      : gmailStatus === "disconnecting"
                        ? "Disconnecting Gmail..."
                        : gmailStatus === "error"
                          ? "Gmail connection needs attention"
                          : "Gmail is not connected"}
              </strong>
              {gmailMessage ? (
                <p className={`message ${gmailMessageType}`}>
                  {gmailMessage}
                </p>
              ) : null}
            </div>
            {gmailStatus === "connected" ? (
              <button className="ghost" type="button" onClick={onDisconnectGmail}>
                Disconnect
              </button>
            ) : (
              <button
                className="ghost"
                type="button"
                onClick={onConnectGmail}
                disabled={["loading", "connecting", "disconnecting"].includes(gmailStatus)}
              >
                {gmailStatus === "connecting" ? "Connecting..." : "Connect Gmail"}
              </button>
            )}
          </div>

          <p className="hint">
            You can edit directly, highlight lines, or paste your own version. Sending uses the
            connected Gmail account and sends the current draft to the address above.
          </p>
        </>
      )}
    </section>
  );
}
