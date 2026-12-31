import type { Step } from "./api";
import { date, humanize } from "./format";
import { DOCUMENT_NAMES, FILE_LABELS, TOOL_LABELS } from "./labels";

/** A file of the context layer, with who keeps it and when it was last reviewed. */
export interface Source {
  file: string;
  system: string;
  owner: string;
  reviewed: string;
}

/** What the agent looked up in one file. */
export interface Lookup {
  source: Source;
  what: string;
}

/** What it looked up in one file on the whole claim, once each. */
export interface FileUsed {
  source: Source;
  items: string[];
}

/** A step's content as JSON, or the text itself when it isn't JSON. */
export function parse(content: string): unknown {
  try {
    return JSON.parse(content);
  } catch {
    return content;
  }
}

/** One field of a JSON object, or undefined. */
export function field(value: unknown, key: string): unknown {
  return typeof value === "object" && value !== null && key in value
    ? (value as Record<string, unknown>)[key]
    : undefined;
}

/** A tool's own name, without the target that the Gateway puts before it. */
export function toolName(shown: string): string {
  return shown.split("___").at(-1) ?? shown;
}

/** A tool in plain words. */
export function toolLabel(shown: string): string {
  const tool = toolName(shown);
  return TOOL_LABELS[tool] ?? tool;
}

/** A tool call in plain words, naming what it asked for. */
export function callLabel(step: Step): string {
  const asked = parse(step.content);
  const said = (key: string) => String(field(asked, key));
  switch (toolName(step.name)) {
    case "lookup_term":
      return `Looked up '${said("term")}'`;
    case "describe_fields":
      return `Read what the fields of a ${said("record").replace("_", " ")} mean`;
    case "get_plan":
      return `Read the ${humanize(said("plan"))} plan`;
    case "search_reference_data":
    case "search_documents":
    case "search_memory":
      return `${toolLabel(step.name)} for '${said("query")}'`;
    case "read_section":
      return `Read the ${DOCUMENT_NAMES[said("document")] ?? "document"}, section ${said("number")}`;
    default:
      return toolLabel(step.name);
  }
}

interface Content {
  asked: Record<string, string>;
  found: {
    sources: Source[];
    definition?: string | null;
    facts?: unknown[];
    sections?: { number: number; file: string }[];
    number?: number;
    title?: string;
  };
}

/** The sections a search found, such as "sections 1, 10". */
function sectionList(numbers: number[]) {
  if (numbers.length === 0) return "nothing found";
  return `${numbers.length === 1 ? "section" : "sections"} ${numbers.join(", ")}`;
}

function described(tool: string, { asked, found }: Content, file: string) {
  switch (tool) {
    case "lookup_term":
      return found.definition
        ? humanize(asked.term)
        : `'${asked.term}': not defined`;
    case "describe_fields":
      return `The fields of a ${asked.record.replace("_", " ")}`;
    case "get_plan":
      return `The ${humanize(asked.plan)} plan and the add-ons`;
    case "get_claim_rules":
      return "All the claim rules";
    case "search_reference_data": {
      const count = found.facts?.length ?? 0;
      return `'${asked.query}': ${String(count)} ${count === 1 ? "fact" : "facts"}`;
    }
    case "search_documents": {
      const here = (found.sections ?? []).filter((one) => one.file === file);
      return `'${asked.query}': ${sectionList(here.map(({ number }) => number))}`;
    }
    default:
      return `${String(found.number)}. ${found.title ?? ""}`;
  }
}

/** What a step looked up in the context layer, for each file it came from. */
export function lookups(step: Step): Lookup[] {
  const content = JSON.parse(step.content) as Content;
  return content.found.sources.map((source) => ({
    source,
    what: described(toolName(step.name), content, source.file),
  }));
}

/** Everything the agent looked up, grouped by file, in the order it first used them. */
export function contextUsed(steps: Step[]): FileUsed[] {
  const used = new Map<string, FileUsed>();
  for (const { source, what } of steps
    .filter(({ kind }) => kind === "lookup")
    .flatMap(lookups)) {
    const file = used.get(source.file) ?? { source, items: [] };
    if (!file.items.includes(what)) file.items.push(what);
    used.set(source.file, file);
  }
  return [...used.values()];
}

/** A file's name in plain words. */
export function fileLabel({ file }: Source): string {
  return FILE_LABELS[file] ?? file;
}

/** Where a file comes from, who owns it and when it was last reviewed. */
export function provenance({ system, owner, reviewed }: Source): string {
  return `${system}. Owner: ${owner}. Reviewed ${date(reviewed)}.`;
}
