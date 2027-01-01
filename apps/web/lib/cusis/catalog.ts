export type Weekday = "MON" | "TUE" | "WED" | "THU" | "FRI";

export type Meeting = {
  day: Weekday;
  startMin: number;
  endMin: number;
  room: string;
};

export type CourseSection = {
  section: string;
  classNbr: string;
  instructor: string;
  meetings: Meeting[];
};

export type PrereqRule = {
  type: "allOf" | "anyOf";
  courses: string[];
};

export type RequirementGroup = "foundation" | "major_core" | "major_elective" | "university_core";

export type CatalogCourse = {
  code: string;
  title: string;
  units: number;
  category: RequirementGroup;
  prereqs?: PrereqRule;
  sections: CourseSection[];
};

export const PILOT_CATALOG: CatalogCourse[] = [
  {
    code: "ENGG1110",
    title: "Problem Solving by Programming",
    units: 3,
    category: "foundation",
    sections: [
      {
        section: "A",
        classNbr: "1042",
        instructor: "Prof. Lam",
        meetings: [
          { day: "MON", startMin: 510, endMin: 615, room: "ERB 407" },
          { day: "WED", startMin: 510, endMin: 555, room: "ERB 407" },
        ],
      },
    ],
  },
  {
    code: "ENGG2440",
    title: "Discrete Mathematics for Engineers",
    units: 3,
    category: "foundation",
    prereqs: { type: "allOf", courses: ["ENGG1110"] },
    sections: [
      {
        section: "A",
        classNbr: "1108",
        instructor: "Dr. Cheng",
        meetings: [
          { day: "TUE", startMin: 630, endMin: 735, room: "MMW 710" },
          { day: "THU", startMin: 630, endMin: 675, room: "MMW 710" },
        ],
      },
    ],
  },
  {
    code: "CSCI1130",
    title: "Introduction to Computing Using Java",
    units: 3,
    category: "foundation",
    sections: [
      {
        section: "A",
        classNbr: "1205",
        instructor: "Dr. Wong",
        meetings: [
          { day: "TUE", startMin: 510, endMin: 615, room: "SHB 833" },
          { day: "FRI", startMin: 510, endMin: 555, room: "SHB 833" },
        ],
      },
    ],
  },
  {
    code: "CSCI2100",
    title: "Data Structures",
    units: 3,
    category: "major_core",
    prereqs: { type: "anyOf", courses: ["ENGG1110", "CSCI1130"] },
    sections: [
      {
        section: "A",
        classNbr: "2011",
        instructor: "Prof. Lo",
        meetings: [
          { day: "MON", startMin: 750, endMin: 855, room: "LSB LT1" },
          { day: "WED", startMin: 750, endMin: 795, room: "LSB LT1" },
        ],
      },
    ],
  },
  {
    code: "CSCI3100",
    title: "Software Engineering",
    units: 3,
    category: "major_core",
    prereqs: { type: "allOf", courses: ["CSCI2100"] },
    sections: [
      {
        section: "A",
        classNbr: "3101",
        instructor: "Prof. Lyu",
        meetings: [
          { day: "MON", startMin: 630, endMin: 735, room: "YIA LT2" },
          { day: "WED", startMin: 630, endMin: 735, room: "YIA LT2" },
        ],
      },
      {
        section: "B",
        classNbr: "3102",
        instructor: "Dr. Lau",
        meetings: [
          { day: "TUE", startMin: 870, endMin: 975, room: "SHB 924" },
          { day: "THU", startMin: 870, endMin: 975, room: "SHB 924" },
        ],
      },
      {
        section: "C",
        classNbr: "3103",
        instructor: "Dr. Lau",
        meetings: [
          { day: "WED", startMin: 630, endMin: 735, room: "ERB 803" },
          { day: "FRI", startMin: 510, endMin: 615, room: "ERB 803" },
        ],
      },
    ],
  },
  {
    code: "CSCI3150",
    title: "Introduction to Operating Systems",
    units: 3,
    category: "major_core",
    prereqs: { type: "allOf", courses: ["CSCI2100"] },
    sections: [
      {
        section: "A",
        classNbr: "3151",
        instructor: "Prof. Lee",
        meetings: [
          { day: "TUE", startMin: 630, endMin: 735, room: "ERB 407" },
          { day: "THU", startMin: 630, endMin: 735, room: "ERB 407" },
        ],
      },
      {
        section: "B",
        classNbr: "3152",
        instructor: "Prof. Lee",
        meetings: [
          { day: "MON", startMin: 990, endMin: 1095, room: "ERB 407" },
          { day: "THU", startMin: 990, endMin: 1035, room: "ERB 407" },
        ],
      },
    ],
  },
  {
    code: "CSCI3160",
    title: "Design and Analysis of Algorithms",
    units: 3,
    category: "major_core",
    prereqs: { type: "allOf", courses: ["CSCI2100", "ENGG2440"] },
    sections: [
      {
        section: "A",
        classNbr: "3161",
        instructor: "Prof. Tao",
        meetings: [
          { day: "MON", startMin: 750, endMin: 855, room: "SC L1" },
          { day: "FRI", startMin: 630, endMin: 675, room: "SC L1" },
        ],
      },
      {
        section: "B",
        classNbr: "3162",
        instructor: "Prof. Tao",
        meetings: [
          { day: "TUE", startMin: 750, endMin: 855, room: "SC L1" },
          { day: "THU", startMin: 750, endMin: 795, room: "SC L1" },
        ],
      },
    ],
  },
  {
    code: "CSCI3250",
    title: "Computers and Society",
    units: 2,
    category: "major_elective",
    sections: [
      {
        section: "A",
        classNbr: "3251",
        instructor: "Dr. Ho",
        meetings: [{ day: "FRI", startMin: 510, endMin: 615, room: "UCC 201" }],
      },
    ],
  },
  {
    code: "STAT2001",
    title: "Basic Concepts in Statistics and Probability I",
    units: 3,
    category: "foundation",
    sections: [
      {
        section: "A",
        classNbr: "4001",
        instructor: "Dr. Chan",
        meetings: [
          { day: "TUE", startMin: 870, endMin: 975, room: "LSB C2" },
          { day: "THU", startMin: 870, endMin: 975, room: "LSB C2" },
        ],
      },
      {
        section: "B",
        classNbr: "4002",
        instructor: "Dr. Chan",
        meetings: [
          { day: "TUE", startMin: 750, endMin: 855, room: "MMW LT1" },
          { day: "THU", startMin: 750, endMin: 855, room: "MMW LT1" },
        ],
      },
      {
        section: "C",
        classNbr: "4003",
        instructor: "Dr. Leung",
        meetings: [
          { day: "FRI", startMin: 630, endMin: 735, room: "LSB C1" },
          { day: "WED", startMin: 870, endMin: 915, room: "LSB C1" },
        ],
      },
    ],
  },
  {
    code: "AIST1000",
    title: "Foundations of Artificial Intelligence",
    units: 3,
    category: "major_elective",
    sections: [
      {
        section: "A",
        classNbr: "5010",
        instructor: "Prof. Lin",
        meetings: [
          { day: "WED", startMin: 870, endMin: 975, room: "TYW LT" },
          { day: "FRI", startMin: 870, endMin: 915, room: "TYW LT" },
        ],
      },
    ],
  },
  {
    code: "UGFH1000",
    title: "In Dialogue with Humanity",
    units: 3,
    category: "university_core",
    sections: [
      {
        section: "A",
        classNbr: "6101",
        instructor: "Dr. Tse",
        meetings: [{ day: "MON", startMin: 870, endMin: 975, room: "CKB 109" }],
      },
      {
        section: "B",
        classNbr: "6102",
        instructor: "Dr. Ho",
        meetings: [{ day: "WED", startMin: 990, endMin: 1095, room: "CKB 109" }],
      },
    ],
  },
  {
    code: "UGFN1000",
    title: "In Dialogue with Nature",
    units: 3,
    category: "university_core",
    sections: [
      {
        section: "A",
        classNbr: "6201",
        instructor: "Dr. Ng",
        meetings: [{ day: "THU", startMin: 990, endMin: 1095, room: "SC L3" }],
      },
    ],
  },
];

export const CATALOG_BY_CODE = new Map(PILOT_CATALOG.map((c) => [c.code, c]));

export const PILOT_REQUIREMENTS = [
  { group: "foundation" as const, targetUnits: 9 },
  { group: "major_core" as const, targetUnits: 12 },
  { group: "university_core" as const, targetUnits: 6 },
];
