/** '@cf/google/gemma-4-26b-a4b-it' -> 'gemma-4-26b-a4b-it' */
export const modelName = (id: string) => id.split('/').at(-1)!
