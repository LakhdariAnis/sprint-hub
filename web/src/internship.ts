// The Internship project's mails (1005): what hubd's /internship routes give, and the writes of y and s.
export type Mail = { folder: string; file: string; followup: boolean; to: string; subject: string; row: number | null; attachments: string[]; command: string; body?: string }
export type Tracker = { rows: { cells: Record<string, string> }[] }

// As in send_mail.py: where a mail is is the folder it sits in.
export const FOLDERS: { id: string; name: string; empty: string }[] = [
  { id: 'to-check', name: 'To check', empty: 'Nothing to check. Drafts land here.' },
  { id: 'to-send', name: 'To send', empty: 'Nothing to send. Mails you check land here.' },
  { id: 'sent', name: 'Sent', empty: 'Nothing sent yet.' },
  { id: 'replies', name: 'Replies', empty: 'No replies saved yet.' },
]

const get = (url: string) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`hubd answered ${r.status}`))))
export const loadMails = (): Promise<Mail[]> => get('/internship/mails')
export const loadTracker = (): Promise<Tracker> => get('/internship/tracker')
export const loadMail = (m: Pick<Mail, 'folder' | 'file'>): Promise<Mail> => get(`/internship/mails/${m.folder}/${m.file}`)

// The company of a mail: its tracker row's, else the address it goes to.
export const companyOf = (m: Mail, t: Tracker | null) => (m.row !== null && t?.rows[m.row]?.cells.company) || m.to

// `y` (`checked`) or `s` (`sent`) on one mail; hubd's reason (409: "not in sent-log yet"…) when it refuses, else null.
export async function mark(m: Pick<Mail, 'file'>, what: 'checked' | 'sent'): Promise<string | null> {
  try {
    const r = await fetch(`/internship/mails/${m.file}/${what}`, { method: 'POST' })
    if (r.ok) return null
    const reply = await r.json().catch(() => null)
    return typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`
  } catch {
    return 'Cannot reach hubd'
  }
}

// Mails are plain text where a line end is a real break ("Kind regards," / name) and lines are not hard-wrapped: markdown would join them. A line end becomes a paragraph end, except before a list item.
export const readable = (body: string) => body.replace(/([^\n])\n(?!\n|\s*(?:[-*] |\d+\. ))/g, '$1\n\n')
