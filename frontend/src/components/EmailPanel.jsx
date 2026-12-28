import AttachResumeToggle from "./AttachResumeToggle";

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
  const busy = generating || Boolean(revising) || sendStatus === "sending";
  const reviseActions = [
    ["improve", "Improve wording"],
    ["concise", "Make concise"],
    ["tone", `Adapt tone: ${tone}`]
  ];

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

      <AttachResumeToggle
        resumeFile={resumeFile}
        checked={attachResume}
        onChange={onAttachResumeChange}
      />

      <div className="actions">
        <button className="ghost" type="button" onClick={onRegenerate} disabled={busy}>
          {generating ? "Generating..." : "Regenerate"}
        </button>
        <button
          className="primary"
          type="button"
          onClick={onSend}
          disabled={busy || gmailStatus !== "connected"}
        >
          {sendStatus === "sending" ? "Sending..." : "Send with Gmail"}
        </button>
      </div>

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
    </section>
  );
}
