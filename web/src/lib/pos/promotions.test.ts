import { describe, expect, it } from "vitest";
import examples from "../../../../shared/promotion-examples.json";
import { applyPromotions } from "./promotions";

describe("promotions match the server", () => {
  it.each(examples as any[])("$name", (c) => {
    const got = applyPromotions(c.lines, c.promotions, c.context);
    expect(got.map(({ line, id, amount }) => ({ line, id, amount }))).toEqual(c.expect);
  });
});
