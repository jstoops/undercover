import { createServer } from "node:http";

// Stands in for the agent's service: it notes each claim the backend asks it to
// pick back up, and a GET lists them. It never works a claim.

const resumed: string[] = [];

createServer((request, response) => {
  const claimId = /^\/claims\/(.+)\/resume$/.exec(request.url ?? "")?.[1];
  if (request.method === "POST" && claimId) resumed.push(claimId);
  response.writeHead(claimId ? 202 : 200, {
    "Content-Type": "application/json",
  });
  response.end(JSON.stringify(resumed));
}).listen(8003, "127.0.0.1");
