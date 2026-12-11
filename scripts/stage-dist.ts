import { cp, rm, stat } from "node:fs/promises";
import { fileURLToPath } from "node:url";

// Hosting runs at the workspace root, while the app builds inside frontend.
// Copy the complete output, including the server and deployment metadata.
const source = fileURLToPath(new URL("../frontend/.output/", import.meta.url));
const destination = fileURLToPath(new URL("../dist/", import.meta.url));
const sourceInfo = await stat(source);
if (!sourceInfo.isDirectory()) {
  throw new Error("Frontend build did not produce a dist directory");
}
await rm(destination, { recursive: true, force: true });
await cp(source, destination, { recursive: true });
console.log("Frontend deployment output staged at workspace dist/");