import { useEffect, useRef, useState } from "react";

import { API_BASE, composeBody, plural, readJson, sendWithGmail } from "../api";
import { loadExampleWorkbook } from "../example";
import AttachResumeToggle from "./AttachResumeToggle";
import ClaimList, { countClaims } from "./ClaimList";

const SEND_LABELS = {
  waiting: "Waiting to send",
  sending: "Sending...",
  sent: "Sent",
  duplicate: "Already emailed",
  error: "Not sent"
};

const isLocked = (row) => ["waiting", "sending", "sent"].includes(row.sendStatus);
const isSendable = (row) => row.status === "done" && !isLocked(row);
const isEdited = (row) => row.editedBody !== undefined;

const describe = (row) => {
  if (row.sendStatus !== "pending") return [SEND_LABELS[row.sendStatus], row.sendStatus];
  if (row.status === "queued") return ["Queued", ""];
  if (row.status === "running") return ["Writing...", "running"];
  if (row.status === "failed") return ["Failed", "error"];
  if (isEdited(row)) return ["Edited", ""];
  const { toReview } = countClaims(row.email.claims);
  return toReview ? [`${toReview} to review`, "warning"] : ["Claims proven", "sent"];
};

export default function BulkEmailPanel({
  resumeFile,
  senderName,
  senderEmail,
  gmailStatus,
  attachResume,
  onAttachResumeChange
}) {
  const [spreadsheet, setSpreadsheet] = useState(null);
  const [filterText, setFilterText] = useState("");
  const [jobId, setJobId] = useState(null);
  const [rows, setRows] = useState([]);
  const [skipped, setSkipped] = useState([]);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [message, setMessage] = useState({ text: "", type: "" });
  const streamRef = useRef(null);
  const isDemo = gmailStatus === "demo";

  useEffect(() => () => streamRef.current?.close(), []);

  const say = (text, type = "") => setMessage({ text, type });

  const updateRow = (index, values) =>
    setRows((current) =>
      current.map((row) => (row.index === index ? { ...row, ...values } : row))
    );

  const followJob = (id) => {
    streamRef.current?.close();
    const stream = new EventSource(`${API_BASE}/bulk-jobs/${id}/events`);
    streamRef.current = stream;
    setIsGenerating(true);

    stream.onmessage = (event) => {
      const changed = new Map(JSON.parse(event.data).rows.map((row) => [row.index, row]));
      setRows((current) => {
        const known = new Set(current.map((row) => row.index));
        const added = [...changed.values()]
          .filter((row) => !known.has(row.index))
          .map((row) => ({ ...row, sendStatus: "pending", selected: false }));
        // Server values are merged in, so edits and send results made here are kept.
        return [...current.map((row) => ({ ...row, ...changed.get(row.index) })), ...added];
      });
    };
    stream.addEventListener("finished", () => {
      stream.close();
      setIsGenerating(false);
    });
    stream.onerror = () => {
      // The browser reconnects by itself unless the server refused the request.
      if (stream.readyState === EventSource.CLOSED) {
        setIsGenerating(false);
        say("The connection to this batch was lost. Drafts that already arrived are kept.", "error");
      }
    };
  };

  const handleUseExample = async () => {
    try {
      setSpreadsheet(await loadExampleWorkbook());
      say("");
    } catch (error) {
      say(error instanceof TypeError ? "Could not reach the server." : error.message, "error");
    }
  };

  const handleGenerate = async () => {
    if (!resumeFile) {
      say("Upload your resume in Step 1 before generating a batch.", "error");
      return;
    }
    if (!spreadsheet) {
      say("Choose the Excel workbook containing the internship rows.", "error");
      return;
    }

    say("");
    setRows([]);
    setSkipped([]);
    setJobId(null);
    setIsGenerating(true);
    try {
      const form = new FormData();
      form.append("resume_file", resumeFile);
      form.append("spreadsheet_file", spreadsheet);
      form.append("filter_text", filterText.trim());
      if (senderName.trim()) form.append("sender_name", senderName.trim());
      if (senderEmail.trim()) form.append("sender_email", senderEmail.trim());

      const response = await fetch(`${API_BASE}/bulk-jobs`, { method: "POST", body: form });
      const data = await readJson(response, "Could not start the email batch.");
      setSkipped(data.skipped);
      if (!data.job_id) {
        setIsGenerating(false);
        say("Every matching row is incomplete. See the skipped rows below.", "error");
        return;
      }
      setJobId(data.job_id);
      followJob(data.job_id);
    } catch (error) {
      setIsGenerating(false);
      say(
        error instanceof TypeError ? "Could not reach the server." : error.message,
        "error"
      );
    }
  };

  const callJob = async (path) => {
    say("");
    try {
      const response = await fetch(`${API_BASE}/bulk-jobs/${jobId}/${path}`, { method: "POST" });
      await readJson(response, "Could not update this batch.");
      return true;
    } catch (error) {
      say(
        error instanceof TypeError ? "Could not reach the server." : error.message,
        "error"
      );
      return false;
    }
  };

  const handleRetry = async (index) => {
    if (await callJob(index === undefined ? "retry" : `retry?index=${index}`)) {
      followJob(jobId);
    }
  };

  // Returns "sent", "duplicate", or "error".
  const sendRow = async (row, allowDuplicate = false) => {
    updateRow(row.index, { sendStatus: "sending", sendError: "" });
    try {
      await sendWithGmail({
        recipient: row.recipient,
        subject: row.editedSubject ?? row.email.subject,
        body: row.editedBody ?? composeBody(row.email),
        attachment: attachResume ? resumeFile : null,
        allowDuplicate
      });
      updateRow(row.index, { sendStatus: "sent", selected: false });
      return "sent";
    } catch (error) {
      const result = error.status === 409 ? "duplicate" : "error";
      updateRow(row.index, {
        sendStatus: result,
        selected: false,
        sendError:
          error instanceof TypeError
            ? "Could not confirm Gmail's response. Check Sent mail before retrying to avoid duplicates."
            : error.message
      });
      return result;
    }
  };

  const handleSendOne = async (row) => {
    setIsSending(true);
    say("");
    const result = await sendRow(row, row.sendStatus === "duplicate");
    if (result === "sent") say(`Sent the email to ${row.recipient}.`, "success");
    setIsSending(false);
  };

  const selected = rows.filter((row) => row.selected && isSendable(row));

  const handleSendSelected = async () => {
    const toReview = selected.filter(
      (row) => !isEdited(row) && countClaims(row.email.claims).toReview
    ).length;
    const warning = toReview ? ` This includes ${plural(toReview, "draft")} with statements to review.` : "";
    if (!window.confirm(`Send ${plural(selected.length, "email")} from your Gmail account?${warning}`)) {
      return;
    }

    setIsSending(true);
    say("");
    const queue = selected;
    queue.forEach((row) => updateRow(row.index, { sendStatus: "waiting" }));
    const counts = { sent: 0, duplicate: 0 };
    for (const [position, row] of queue.entries()) {
      const result = await sendRow(row);
      if (result === "error") {
        queue
          .slice(position + 1)
          .forEach((next) => updateRow(next.index, { sendStatus: "pending" }));
        say(
          `Stopped after ${plural(counts.sent, "email")}: the message to ${row.recipient} was not confirmed. The rest are still selected.`,
          "error"
        );
        setIsSending(false);
        return;
      }
      counts[result] += 1;
    }
    const duplicates = counts.duplicate
      ? ` ${counts.duplicate} skipped because you already emailed that contact.`
      : "";
    say(`Sent ${plural(counts.sent, "email")}.${duplicates}`, "success");
    setIsSending(false);
  };

  const selectProven = () =>
    setRows((current) =>
      current.map((row) => ({
        ...row,
        selected:
          isSendable(row) &&
          row.sendStatus === "pending" &&
          !isEdited(row) &&
          countClaims(row.email.claims).toReview === 0
      }))
    );

  const done = rows.filter((row) => row.status === "done").length;
  const failed = rows.filter((row) => row.status === "failed").length;

  return (
    <section className="panel bulk-panel">
      <div className="panel-header">
        <h2>Generate emails from a spreadsheet</h2>
        <span className="badge">Bulk</span>
      </div>
      <p className="hint">
        Upload the internship workbook. The app scans every sheet for internship subject,
        company, and contact-email columns, then writes one personalized email per matching
        row with the resume from Step 1. Nothing is sent until you select and confirm it.
      </p>

      <div className="field">
        <label htmlFor="internship-workbook">Internship workbook (.xlsx)</label>
        <input
          id="internship-workbook"
          type="file"
          accept=".xlsx"
          onChange={(event) => setSpreadsheet(event.target.files?.[0] || null)}
        />
        <div className="example">
          <p className="hint">
            {spreadsheet
              ? `Selected: ${spreadsheet.name}`
              : "Or try ten made-up internships."}
          </p>
          <button
            className="ghost"
            type="button"
            onClick={handleUseExample}
            disabled={isGenerating || isSending}
          >
            Use the example workbook
          </button>
        </div>
      </div>

      <div className="field">
        <label htmlFor="internship-filter">Filter (optional)</label>
        <input
          id="internship-filter"
          type="text"
          placeholder="For example: BIO, Maroc, or AI"
          value={filterText}
          onChange={(event) => setFilterText(event.target.value)}
        />
        <span className="hint">
          Matches text in any column of each row. Leave empty to process all eligible rows.
        </span>
      </div>

      {isDemo ? null : (
        <AttachResumeToggle
          resumeFile={resumeFile}
          checked={attachResume}
          onChange={onAttachResumeChange}
        />
      )}

      <button
        className="primary"
        type="button"
        onClick={handleGenerate}
        disabled={isGenerating || isSending}
      >
        {isGenerating ? "Generating..." : "Generate drafts"}
      </button>

      {rows.length ? (
        <div className="bulk-progress">
          <progress value={done + failed} max={rows.length} aria-label="Generated emails" />
          <span aria-live="polite">
            {done} of {rows.length} ready{failed ? `, ${failed} failed` : ""}
          </span>
          {isGenerating ? (
            <button className="ghost" type="button" onClick={() => callJob("stop")}>
              Stop
            </button>
          ) : failed ? (
            <button className="ghost" type="button" onClick={() => handleRetry()}>
              Retry failed ({failed})
            </button>
          ) : null}
        </div>
      ) : null}

      {message.text ? (
        <p className={`message ${message.type}`} role="status">
          {message.text}
        </p>
      ) : null}

      {skipped.length ? (
        <details className="skipped-rows">
          <summary>Skipped rows ({skipped.length})</summary>
          <ul>
            {skipped.map((row) => (
              <li key={`${row.worksheet}-${row.row_number}`}>
                {row.worksheet}, row {row.row_number}: {row.reason}
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {rows.length ? (
        <div className="bulk-drafts">
          {isDemo ? (
            <p className="hint">Open a draft to read it. Sending is switched off in this demo.</p>
          ) : (
            <div className="bulk-send-bar">
              <button
                className="ghost"
                type="button"
                onClick={selectProven}
                disabled={isSending || !done}
              >
                Select drafts with proven claims
              </button>
              <button
                className="primary"
                type="button"
                onClick={handleSendSelected}
                disabled={isSending || !selected.length || gmailStatus !== "connected"}
              >
                {isSending ? "Sending..." : `Send selected (${selected.length})`}
              </button>
            </div>
          )}
          {!isDemo && gmailStatus !== "connected" ? (
            <p className="hint">Connect Gmail in Step 2 to send drafts.</p>
          ) : null}

          {rows.map((row) => {
            const [label, tone] = describe(row);
            return (
              <div className="bulk-row" key={row.index}>
                {isDemo ? null : (
                  <input
                    type="checkbox"
                    aria-label={`Select the email to ${row.company}`}
                    checked={row.selected && isSendable(row)}
                    disabled={isSending || !isSendable(row)}
                    onChange={(event) =>
                      updateRow(row.index, { selected: event.target.checked })
                    }
                  />
                )}
                <details className="bulk-draft">
                  <summary>
                    <span>{row.company} — {row.internship_subject}</span>
                    <span className={`draft-status ${tone}`}>{label}</span>
                  </summary>
                  <div className="bulk-draft-content">
                    <p><strong>To:</strong> {row.recipient}</p>
                    <p><strong>Source:</strong> {row.worksheet}, row {row.row_number}</p>
                    {row.status === "failed" ? (
                      <>
                        <p className="message error">{row.error}</p>
                        <button
                          className="ghost"
                          type="button"
                          onClick={() => handleRetry(row.index)}
                          disabled={isGenerating}
                        >
                          Retry this row
                        </button>
                      </>
                    ) : null}
                    {row.status === "done" ? (
                      <>
                        <div className="field">
                          <label htmlFor={`bulk-subject-${row.index}`}>Subject</label>
                          <input
                            id={`bulk-subject-${row.index}`}
                            value={row.editedSubject ?? row.email.subject}
                            disabled={isLocked(row)}
                            onChange={(event) =>
                              updateRow(row.index, { editedSubject: event.target.value })
                            }
                          />
                        </div>
                        <div className="field">
                          <label htmlFor={`bulk-body-${row.index}`}>Email</label>
                          <textarea
                            id={`bulk-body-${row.index}`}
                            rows={11}
                            value={row.editedBody ?? composeBody(row.email)}
                            disabled={isLocked(row)}
                            onChange={(event) =>
                              updateRow(row.index, { editedBody: event.target.value })
                            }
                          />
                        </div>
                        {isEdited(row) ? (
                          <p className="message warning">
                            You edited this draft, so its claim check no longer applies.
                          </p>
                        ) : (
                          <ClaimList claims={row.email.claims} />
                        )}
                        {row.sendError ? <p className="message error">{row.sendError}</p> : null}
                        {!isDemo && !isLocked(row) ? (
                          <button
                            className="ghost"
                            type="button"
                            disabled={isSending || gmailStatus !== "connected"}
                            onClick={() => handleSendOne(row)}
                          >
                            {row.sendStatus === "duplicate" ? "Send anyway" : "Send this email"}
                          </button>
                        ) : null}
                      </>
                    ) : null}
                  </div>
                </details>
              </div>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}
