// Step 1114: `n` on a project writes a new step in a chat.

// What the box opens with; Anis types what the step does after it.
export const newStepText = (sprint: number | null) => `Use the new-sprint-step skill to write a new step${sprint === null ? '' : ` of sprint ${sprint}`}. The step should: `
