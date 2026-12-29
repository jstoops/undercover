import { createServer } from "node:http";
import { text } from "node:stream/consumers";

// Stands in for the agent's service: it notes each request the backend makes, to
// pick a claim back up or to start a run, and a GET lists them. It never works a
// claim.

const asked: { path: string; body: unknown }[] = [];

async function note(path: string, body: Promise<string>) {
  asked.push({ path, body: JSON.parse((await body) || "null") as unknown });
}

createServer((request, response) => {
  const posted = request.method === "POST";
  const noted = posted ? note(request.url ?? "", text(request)) : null;
  void Promise.resolve(noted).then(() => {
    response.writeHead(posted ? 202 : 200, {
      "Content-Type": "application/json",
    });
    response.end(JSON.stringify(asked));
  });
}).listen(8003, "127.0.0.1");
