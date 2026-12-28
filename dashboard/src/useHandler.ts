import { createContext, useContext } from "react";
import type { Handler } from "./api";

export const HandlerContext = createContext<Handler | null>(null);

/** The handler who is signed in, on any page. */
export function useHandler(): Handler {
  const handler = useContext(HandlerContext);
  if (handler === null) throw new Error("No handler is signed in");
  return handler;
}
