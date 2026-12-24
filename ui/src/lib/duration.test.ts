import { expect, it } from "vitest";
import { durationText } from "./duration";

it("writes a duration as short as it can be read", () => {
  expect([0, 8_900, 65_000, 3_720_000].map(durationText)).toEqual(["0s", "8s", "1m 05s", "1h 02m"]);
});
