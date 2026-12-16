import assert from "node:assert/strict";
import test from "node:test";

import { csvCell, transferCsvFilename, transfersToCsv } from "../src/lib/csv.ts";

test("csvCell escapes commas, quotes, and newlines", () => {
  assert.equal(csvCell("plain"), "plain");
  assert.equal(csvCell("a,b"), '"a,b"');
  assert.equal(csvCell('he said "hi"'), '"he said ""hi"""');
  assert.equal(csvCell("line1\nline2"), '"line1\nline2"');
  assert.equal(csvCell(null), "");
});

test("transfersToCsv exports only filtered rows with the required columns", () => {
  const base = {
    chain: "tron",
    timestamp: "2026-11-07T17:02:27Z",
    direction: "out",
    contract: null,
    usd_value: 600975.34,
    usd_basis: "current",
    from_addr: "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73",
    to_addr: "TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5",
    method: "Transfer, swap",
    explorer_url: "https://tronscan.org/#/transaction/0xabc",
    evidence_id: "ev_0013",
  };
  const rows = [
    {
      ...base,
      tx_hash: "0xabc",
      symbol: "USDT",
      amount: 601751.597,
      amount_exact: "601751.597",
    },
    {
      ...base,
      tx_hash: "0xdef",
      symbol: "TRX",
      amount: 766.498831,
      amount_exact: "766.498831",
      direction: "in",
    },
  ];
  const csv = transfersToCsv([rows[0]]);
  const lines = csv.trimEnd().split("\r\n");
  assert.equal(
    lines[0],
    "date_utc,chain,direction,method,amount,symbol,usd_value,from,to,tx_hash,explorer_url",
  );
  assert.equal(lines.length, 2);
  assert.match(lines[1], /^2026-11-07T17:02:27Z,tron,out,"Transfer, swap",601751\.597,USDT,600975\.34,/);
  assert.doesNotMatch(csv, /0xdef/);
});

test("transferCsvFilename is deterministic and slugged", () => {
  assert.equal(
    transferCsvFilename("TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"),
    "azimuth-txpryvpxuqru-transfers.csv",
  );
});
