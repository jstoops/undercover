import { createServer } from "node:http";
import { text } from "node:stream/consumers";

// Stands in for the agent's AgentCore app: it accepts each payload the backend posts
// to /invocations, answers /ping, and lists the payloads at /asked. It works nothing.

const asked: unknown[] = [];

const answers = new Map<string, unknown>([
  ["/invocations", { accepted: true }],
  ["/ping", { status: "Healthy" }],
  ["/asked", asked],
]);

createServer((request, response) => {
  void text(request).then((body) => {
    if (body) asked.push(JSON.parse(body));
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(answers.get(request.url ?? "")));
  });
}).listen(8003, "127.0.0.1");
