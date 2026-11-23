import aist25 from "../../../data/cusis/requirements/2025-26/aist.json" with { type: "json" };
import chll25 from "../../../data/cusis/requirements/2025-26/chll.json" with { type: "json" };
import csci25 from "../../../data/cusis/requirements/2025-26/csci.json" with { type: "json" };
import college25 from "../../../data/cusis/requirements/2025-26/new-asia.json" with {
  type: "json",
};
import policy25 from "../../../data/cusis/requirements/2025-26/term-policy.json" with {
  type: "json",
};
import core25 from "../../../data/cusis/requirements/2025-26/university-core.json" with {
  type: "json",
};
import aist26 from "../../../data/cusis/requirements/2026-27/aist.json" with { type: "json" };
import chll26 from "../../../data/cusis/requirements/2026-27/chll.json" with { type: "json" };
import csci26 from "../../../data/cusis/requirements/2026-27/csci.json" with { type: "json" };
import college26 from "../../../data/cusis/requirements/2026-27/new-asia.json" with {
  type: "json",
};
import policy26 from "../../../data/cusis/requirements/2026-27/term-policy.json" with {
  type: "json",
};
import core26 from "../../../data/cusis/requirements/2026-27/university-core.json" with {
  type: "json",
};
import { type Intake, parseRequirementSet, termPolicySchema } from "./rules.ts";

const pilot = {
  "2025-26": {
    aist: aist25,
    csci: csci25,
    chll: chll25,
    core: core25,
    college: college25,
    policy: policy25,
  },
  "2026-27": {
    aist: aist26,
    csci: csci26,
    chll: chll26,
    core: core26,
    college: college26,
    policy: policy26,
  },
};
export type PilotProgramme = "aist" | "csci" | "chll";

export function loadPilotRequirements(
  input: { programme: PilotProgramme; intake: Intake; college: "new-asia" },
  mode: "production" | "draft" = "production",
) {
  const data = pilot[input.intake];
  if (
    !data ||
    !["aist", "chll", "csci"].includes(input.programme) ||
    input.college !== "new-asia"
  ) {
    throw new Error("Unsupported pilot programme, intake or college");
  }
  const requirements = [data[input.programme], data.core, data.college].map((raw) =>
    parseRequirementSet(raw, mode),
  );
  const policy = termPolicySchema.parse(data.policy);
  if (policy.intake !== input.intake || requirements.some((set) => set.intake !== input.intake)) {
    throw new Error("Pilot rules and term policy must use the requested intake");
  }
  return { requirements, policy, programmeNames: requirements[0]?.programmeNames ?? [] };
}
