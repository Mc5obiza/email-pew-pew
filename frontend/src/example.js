// A fictional candidate, so visitors can try the app without uploading their own resume.
const RESUME = `Lina Haddad
Computer science student, 3rd year
Built a REST API with Python and FastAPI for a campus lost-and-found app used by about 200 students
Wrote unit tests with pytest for the same app
Helped migrate a small PostgreSQL database during a 2-month internship at a local web agency
Familiar with Docker and Git
Coursework in operating systems and databases
Speaks Arabic, French, and English
`;

const WORKBOOK_NAME = "example-internships.xlsx";

export const exampleInputs = () => ({
  resumeFile: new File([RESUME], "example-resume.txt", { type: "text/plain" }),
  companyDescription: `Company: Nordic Ledger
Internship: Platform engineering intern

We run payment services for banks. We look for experience with Kubernetes, Terraform, and monitoring in production, plus solid Python.`,
  senderName: "Lina Haddad",
  senderEmail: "lina@example.com"
});

export const loadExampleWorkbook = async () => {
  const response = await fetch(`${import.meta.env.BASE_URL}${WORKBOOK_NAME}`);
  if (!response.ok) throw new Error("Could not load the example workbook.");
  return new File([await response.blob()], WORKBOOK_NAME);
};
