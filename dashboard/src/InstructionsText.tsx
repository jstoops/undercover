import Markdown from "react-markdown";

/** The page has its own h1 and h2, so the instructions' headings start at h3. */
const HEADINGS = { h1: "h3", h2: "h4", h3: "h5" } as const;

/** The claim agent's instructions as formatted text, read only. */
export function InstructionsText({ text }: Readonly<{ text: string }>) {
  return (
    <div className="instructions">
      <Markdown components={HEADINGS}>{text}</Markdown>
    </div>
  );
}
