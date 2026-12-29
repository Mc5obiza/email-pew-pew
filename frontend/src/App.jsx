import { useEffect, useMemo, useState } from "react";

import EmailPanel from "./components/EmailPanel";
import BulkEmailPanel from "./components/BulkEmailPanel";
import InputPanel from "./components/InputPanel";
import Topbar from "./components/Topbar";
import { API_BASE, checkClaims, composeBody, readJson, sendWithGmail } from "./api";
import { exampleInputs } from "./example";

const toneOptions = [
  "Startup",
  "Corporate",
  "AI Company",
  "Data Company",
  "Formal"
];

export default function App() {
  const [resumeFile, setResumeFile] = useState(null);
  const [companyDescription, setCompanyDescription] = useState("");
  const [tone, setTone] = useState("Formal");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [senderName, setSenderName] = useState("");
  const [senderEmail, setSenderEmail] = useState("");
  const [recipientEmail, setRecipientEmail] = useState("");
  const [status, setStatus] = useState("idle");
  const [message, setMessage] = useState("");
  // "demo" means the server has switched Gmail off for the public demo.
  const [gmailStatus, setGmailStatus] = useState("loading");
  const [gmailEmail, setGmailEmail] = useState("");
  const [gmailMessage, setGmailMessage] = useState("");
  const [gmailMessageType, setGmailMessageType] = useState("success");
  const [sendStatus, setSendStatus] = useState("idle");
  const [attachResume, setAttachResume] = useState(true);
  const [revising, setRevising] = useState("");
  const [reviseError, setReviseError] = useState("");
  // The review belongs to one exact text, so an edited draft is shown as out of date.
  const [review, setReview] = useState(null);
  const [checking, setChecking] = useState(false);
  const [isDuplicate, setIsDuplicate] = useState(false);
  const [theme, setTheme] = useState(() =>
    window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light"
  );

  const accent = useMemo(() => (theme === "dark" ? "#7ab0ff" : "#2b5fd9"), [theme]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const refreshGmailStatus = async () => {
    const config = await readJson(await fetch(`${API_BASE}/config`), "Could not reach the server.");
    if (config.demo) {
      setGmailStatus("demo");
      return;
    }
    const response = await fetch(`${API_BASE}/auth/gmail/status`, {
      credentials: "include"
    });
    if (!response.ok) {
      throw new Error("Could not check Gmail connection.");
    }
    const data = await response.json();
    setGmailStatus(data.connected ? "connected" : "disconnected");
    setGmailEmail(data.email || "");
  };

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const gmailResult = query.get("gmail");
    const gmailError = query.get("gmail_error");

    if (gmailResult === "connected") {
      setGmailMessageType("success");
      setGmailMessage("Gmail connected successfully.");
    } else if (gmailError) {
      const messages = {
        authorization_cancelled: "Gmail connection was cancelled.",
        authorization_failed: "Gmail authorization failed. Please try again.",
        invalid_state: "Gmail authorization expired. Please connect again."
      };
      setGmailMessage(messages[gmailError] || "Could not connect Gmail. Please try again.");
      setGmailMessageType("error");
    }

    if (gmailResult || gmailError) {
      window.history.replaceState({}, "", window.location.pathname);
    }

    refreshGmailStatus().catch((error) => {
      setGmailStatus("error");
      setGmailMessageType("error");
      setGmailMessage(
        error instanceof TypeError ? "Could not reach the server." : error.message
      );
    });
  }, []);

  const handleFileChange = (file) => {
    setResumeFile(file);
  };

  const handleUseExample = () => {
    const example = exampleInputs();
    setResumeFile(example.resumeFile);
    setCompanyDescription(example.companyDescription);
    setSenderName(example.senderName);
    setSenderEmail(example.senderEmail);
    setMessage("");
    setStatus("idle");
  };

  const buildCompanyText = () => {
    if (!companyDescription.trim()) {
      return "";
    }
    return `Tone: ${tone}\n${companyDescription.trim()}`;
  };

  const handleGenerate = async () => {
    setMessage("");

    if (!resumeFile) {
      setMessage("Upload your resume to generate the email.");
      setStatus("error");
      return;
    }

    if (!companyDescription.trim()) {
      setMessage("Add a company description or internship posting.");
      setStatus("error");
      return;
    }

    setStatus("loading");

    try {
      const form = new FormData();
      form.append("resume_file", resumeFile);
      form.append("company_description", buildCompanyText());
      if (senderName.trim()) {
        form.append("sender_name", senderName.trim());
      }
      if (senderEmail.trim()) {
        form.append("sender_email", senderEmail.trim());
      }

      const response = await fetch(`${API_BASE}/generate-email/from-file`, {
        method: "POST",
        body: form
      });

      const data = await readJson(response, "Generation failed.");
      setSubject(data.subject || "");
      const nextBody = composeBody(data);
      setBody(nextBody);
      setReview({ claims: data.claims, body: nextBody, rewrites: data.rewrites });
      setReviseError("");
      setStatus("success");
    } catch (error) {
      setStatus("error");
      setMessage(error instanceof TypeError ? "Could not reach the server." : error.message);
    }
  };

  const handleRevise = async (action) => {
    setRevising(action);
    setReviseError("");
    try {
      const response = await fetch(`${API_BASE}/revise-email`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, subject, body, tone })
      });
      const data = await readJson(response, "Could not revise the email. Your draft is unchanged.");
      setSubject(data.subject || subject);
      setBody(data.body || body);
    } catch (error) {
      setReviseError(
        error instanceof TypeError
          ? "Could not reach the server. Your draft is unchanged."
          : error.message
      );
    } finally {
      setRevising("");
    }
  };

  const handleCheckClaims = async () => {
    if (!resumeFile) {
      setReviseError("Upload your resume in Step 1 to check the claims.");
      return;
    }
    setChecking(true);
    setReviseError("");
    try {
      const data = await checkClaims(resumeFile, body);
      setReview({ claims: data.claims, body, rewrites: 0 });
    } catch (error) {
      setReviseError(
        error instanceof TypeError
          ? "Could not reach the server. Your draft is unchanged."
          : error.message
      );
    } finally {
      setChecking(false);
    }
  };

  const handleConnectGmail = async () => {
    setGmailStatus("connecting");
    setGmailMessage("");
    setGmailMessageType("success");
    try {
      const response = await fetch(`${API_BASE}/auth/gmail/login`, {
        credentials: "include"
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || "Could not start Gmail authorization.");
      }
      window.location.assign(data.authorization_url);
    } catch (error) {
      setGmailStatus("error");
      setGmailMessageType("error");
      setGmailMessage(error.message || "Could not start Gmail authorization.");
    }
  };

  const handleDisconnectGmail = async () => {
    setGmailStatus("disconnecting");
    setGmailMessage("");
    try {
      const response = await fetch(`${API_BASE}/auth/gmail/disconnect`, {
        method: "DELETE",
        credentials: "include"
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || "Could not disconnect Gmail.");
      }
      setGmailStatus("disconnected");
      setGmailEmail("");
      setGmailMessageType(data.revoked ? "success" : "error");
      setGmailMessage(
        data.revoked
          ? "Gmail was disconnected and its authorization was revoked."
          : "Disconnected from this app, but Google could not revoke access. Remove this app in your Google Account security settings."
      );
    } catch (error) {
      setGmailStatus("error");
      setGmailMessageType("error");
      setGmailMessage(error.message || "Could not disconnect Gmail.");
    }
  };

  const handleSend = async (allowDuplicate = false) => {
    setGmailMessage("");
    setIsDuplicate(false);
    if (gmailStatus !== "connected") {
      setSendStatus("error");
      setGmailMessageType("error");
      setGmailMessage("Connect Gmail before sending this draft.");
      return;
    }
    if (!recipientEmail.trim() || !subject.trim() || !body.trim()) {
      setSendStatus("error");
      setGmailMessageType("error");
      setGmailMessage("Enter a recipient, subject, and email body before sending.");
      return;
    }

    setSendStatus("sending");
    try {
      await sendWithGmail({
        recipient: recipientEmail.trim(),
        subject: subject.trim(),
        body: body.trim(),
        attachment: attachResume ? resumeFile : null,
        allowDuplicate
      });
      setSendStatus("success");
      setGmailMessageType("success");
      setGmailMessage("Email sent successfully with Gmail.");
    } catch (error) {
      setSendStatus("error");
      setIsDuplicate(error.status === 409);
      setGmailMessageType("error");
      setGmailMessage(
        error instanceof TypeError
          ? "Could not confirm Gmail's response. Check Sent mail before retrying to avoid duplicates."
          : error.message || "Gmail could not send this message. Your draft is unchanged."
      );
    }
  };

  const toggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  };

  return (
    <div className="app" style={{ "--accent": accent }}>
      <Topbar theme={theme} onToggleTheme={toggleTheme} />

      <main className="grid">
        <InputPanel
          resumeFile={resumeFile}
          onFileChange={handleFileChange}
          companyDescription={companyDescription}
          onCompanyDescriptionChange={setCompanyDescription}
          tone={tone}
          onToneChange={setTone}
          toneOptions={toneOptions}
          senderName={senderName}
          onSenderNameChange={setSenderName}
          senderEmail={senderEmail}
          onSenderEmailChange={setSenderEmail}
          onGenerate={handleGenerate}
          onUseExample={handleUseExample}
          status={status}
          message={message}
        />

        <EmailPanel
          subject={subject}
          onSubjectChange={setSubject}
          recipientEmail={recipientEmail}
          onRecipientEmailChange={(value) => {
            setRecipientEmail(value);
            setIsDuplicate(false);
          }}
          body={body}
          onBodyChange={setBody}
          tone={tone}
          onRevise={handleRevise}
          revising={revising}
          reviseError={reviseError}
          review={review}
          checking={checking}
          onCheckClaims={handleCheckClaims}
          isDuplicate={isDuplicate}
          onRegenerate={handleGenerate}
          generating={status === "loading"}
          resumeFile={resumeFile}
          attachResume={attachResume}
          onAttachResumeChange={setAttachResume}
          onSend={handleSend}
          gmailStatus={gmailStatus}
          gmailEmail={gmailEmail}
          gmailMessage={gmailMessage}
          gmailMessageType={gmailMessageType}
          sendStatus={sendStatus}
          onConnectGmail={handleConnectGmail}
          onDisconnectGmail={handleDisconnectGmail}
        />
      </main>
      <BulkEmailPanel
        resumeFile={resumeFile}
        senderName={senderName}
        senderEmail={senderEmail}
        gmailStatus={gmailStatus}
        attachResume={attachResume}
        onAttachResumeChange={setAttachResume}
      />
    </div>
  );
}
