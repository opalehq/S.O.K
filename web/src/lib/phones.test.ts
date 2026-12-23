import { expect, test } from "vitest";

import { cleanAddress, phoneLink, reachable, spacedCode } from "./phones.svelte";

test("the QR code holds the address and the code", () => {
  const link = phoneLink(" https://sok.example.com:8443/nas/ ", "ABCDEFGH");
  expect(link).toBe("sok://link?address=https%3A%2F%2Fsok.example.com%3A8443%2Fnas&code=ABCDEFGH");
  const read = new URL(link).searchParams;
  expect(read.get("address")).toBe("https://sok.example.com:8443/nas");
  expect(read.get("code")).toBe("ABCDEFGH");
});

test("the code reads in two groups", () => {
  expect(spacedCode("ABCDEFGH")).toBe("ABCD-EFGH");
});

test("an address loses its last slash", () => {
  expect(cleanAddress(" http://nas:8080/ ")).toBe("http://nas:8080");
});

test("a phone cannot open the address a computer gives to itself", () => {
  for (const address of [
    "http://localhost:8080",
    "http://sok.localhost",
    "http://127.0.0.1:8080",
    "http://[::1]:8080",
    "http://0.0.0.0:8080",
    "nas:8080",
    "ftp://nas",
    "",
  ]) {
    expect(reachable(address), address).toBe(false);
  }
  for (const address of [
    "http://192.168.1.20:8080",
    "http://nas.local",
    "https://sok.example.com",
  ]) {
    expect(reachable(address), address).toBe(true);
  }
});
