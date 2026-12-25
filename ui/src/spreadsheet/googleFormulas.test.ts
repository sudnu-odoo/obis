import { describe, expect, it } from "vitest";
import { forEngine, unwrap } from "./googleFormulas";

const wrapped = (formula: string, last: string) =>
  `=IFERROR(__xludf.DUMMYFUNCTION("${formula.replaceAll('"', '""')}"),${last})`;
const one = (content: string) => forEngine([{ col: 0, row: 0, content }])[0];

describe("Google's own formulas", () => {
  it("reads back the formula and its last result", () => {
    expect(unwrap(wrapped('FILTER(A1:A3,B1:B3="x")', '"one"'))).toEqual({
      formula: '=FILTER(A1:A3,B1:B3="x")',
      lastResult: '"one"',
    });
    expect(unwrap("=A1+1")).toEqual({ formula: null, lastResult: "" });
  });

  it("writes LET out, inner names first", () => {
    expect(one(wrapped("LET(a,A1,b,a+1,a*b)", "2"))).toBe("=((A1)*((A1)+1))");
  });

  it("leaves text and sheet names alone when it writes LET out", () => {
    expect(one(wrapped(`LET(a,A1,IF('a b'!C1="a",a,0))`, "0"))).toBe(`=(IF('a b'!C1="a",(A1),0))`);
  });

  it("keeps the last result of a formula the engine cannot calculate", () => {
    expect(one(wrapped("MAP(A1:A3,LAMBDA(x,x+1))", "7"))).toBe("=7");
  });

  it("empties the cells a calculated list fills again, and keeps the others", () => {
    const spilled = '=IFERROR(__xludf.DUMMYFUNCTION("""COMPUTED_VALUE"""),"two")';
    const below = { col: 0, row: 1, content: spilled };
    const first = (formula: string) => ({ col: 0, row: 0, content: wrapped(formula, '"one"') });
    expect(forEngine([first("FILTER(B1:B3,B1:B3<>1)"), below])[1]).toBe("");
    expect(forEngine([first("MAP(B1:B3,LAMBDA(x,x))"), below])[1]).toBe('="two"');
  });

  it("leaves other cells as they are", () => {
    expect(one("Sales")).toBe("Sales");
    expect(one("=SUM(A1:A3)")).toBe("=SUM(A1:A3)");
  });
});
