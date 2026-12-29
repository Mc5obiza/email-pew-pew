export default function InputPanel({
  resumeFile,
  onFileChange,
  companyDescription,
  onCompanyDescriptionChange,
  tone,
  onToneChange,
  toneOptions,
  senderName,
  onSenderNameChange,
  senderEmail,
  onSenderEmailChange,
  onGenerate,
  onUseExample,
  status,
  message
}) {
  const handleFileInput = (event) => {
    const file = event.target.files?.[0] || null;
    onFileChange(file);
  };

  return (
    <section className="panel">
      <div className="panel-header">
        <h2>Inputs</h2>
        <span className="badge">Step 1</span>
      </div>

      <div className="example">
        <p className="hint">No resume at hand? Try a made-up student and a real-looking posting.</p>
        <button
          className="ghost"
          type="button"
          onClick={onUseExample}
          disabled={status === "loading"}
        >
          Use the example
        </button>
      </div>

      <div className="field">
        <span className="field-title">Resume</span>
        <label className="upload">
          <input
            className="upload-input"
            type="file"
            accept=".pdf,.docx,.txt"
            onChange={handleFileInput}
          />
          <span className="upload-cta">Choose file</span>
          <div className="upload-meta">
            <p>{resumeFile ? resumeFile.name : "PDF, DOCX, or TXT"}</p>
            <span>Its text goes to the AI provider to write the email. This app does not store it.</span>
          </div>
        </label>
      </div>

      <div className="field">
        <label htmlFor="company-description">Company description</label>
        <textarea
          id="company-description"
          placeholder="Paste the internship posting or a short company overview."
          rows={7}
          value={companyDescription}
          onChange={(event) => onCompanyDescriptionChange(event.target.value)}
        />
      </div>

      <div className="field split">
        <div>
          <label htmlFor="tone">Tone</label>
          <select id="tone" value={tone} onChange={(event) => onToneChange(event.target.value)}>
            {toneOptions.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="sender-name">Sender</label>
          <input
            id="sender-name"
            type="text"
            placeholder="Your name"
            value={senderName}
            onChange={(event) => onSenderNameChange(event.target.value)}
          />
        </div>
      </div>

      <div className="field">
        <label htmlFor="sender-email">Email</label>
        <input
          id="sender-email"
          type="email"
          placeholder="you@email.com"
          value={senderEmail}
          onChange={(event) => onSenderEmailChange(event.target.value)}
        />
      </div>

      <button className="primary" onClick={onGenerate} type="button" disabled={status === "loading"}>
        {status === "loading" ? "Generating..." : "Generate email"}
      </button>

      {status === "loading" ? (
        <p className="hint" role="status">
          Writing a draft, checking every claim, and rewriting if needed. This takes about 20
          seconds.
        </p>
      ) : null}
      {message ? <p className={`message ${status}`} role="alert">{message}</p> : null}
    </section>
  );
}
