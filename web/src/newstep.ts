// Step 1114: `n` on a project writes a new step in a chat.

// What the box opens with; Anis types what the step does after it.
export const newStepText = (sprint: number | null) => `Use the new-sprint-step skill to write a new step${sprint === null ? '' : ` of sprint ${sprint}`}. The step should: `

// The step ids whose spec (`sprint/<id>-<slug>.md`, not a checklist or the archive) these tool calls wrote.
export const specsWritten = (tools: { name: string; input: string; error?: boolean }[]) =>
  tools.flatMap((t) => (t.name === 'Write' && !t.error && t.input.match(/^file_path: (?:.*\/)?sprint\/([a-z]?\d+[a-z]?)-[^/\n]*\.md$/m)?.[1]) || [])
