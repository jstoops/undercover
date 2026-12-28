import { createServer } from "node:http";
import { JUDGE } from "./api.ts";

// Stands in for the judge at OpenRouter: every explanation it is asked about gets
// a B. The answer has the shape of OpenRouter's Decisions endpoint.

const GRADED = {
  model: "typesafe/jev-1.13",
  answers: {
    grade: {
      type: "score",
      score: 1.9,
      probabilities: { "0": 0, "1": 0.2, "2": 0.7, "3": 0.1 },
    },
    same_grounds: { type: "noul", noul: 0.92 },
    same_section: { type: "noul", noul: 0.88 },
  },
  usage: { input_tokens: 500, output_tokens: 3, cost: 0.0001 },
};

createServer((request, response) => {
  request.resume();
  request.on("end", () => {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(GRADED));
  });
}).listen(Number(new URL(JUDGE).port), "127.0.0.1");
