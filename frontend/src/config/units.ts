export interface UnitGroup {
  label: string;
  options: { value: string; label: string }[];
}

export const CUSTOM_UNIT_VALUE = "__custom__";

export const UNIT_GROUPS: UnitGroup[] = [
  {
    label: "Count",
    options: [
      { value: "Piece (pcs)", label: "Piece (pcs)" },
      { value: "Unit (unit)", label: "Unit (unit)" },
      { value: "Pair (pair)", label: "Pair (pair)" },
      { value: "Set (set)", label: "Set (set)" },
      { value: "Dozen (dozen)", label: "Dozen (dozen)" },
    ],
  },
  {
    label: "Weight",
    options: [
      { value: "Kilogram (kg)", label: "Kilogram (kg)" },
      { value: "Gram (g)", label: "Gram (g)" },
      { value: "Milligram (mg)", label: "Milligram (mg)" },
      { value: "Metric Ton (t)", label: "Metric Ton (t)" },
      { value: "Pound (lb)", label: "Pound (lb)" },
    ],
  },
  {
    label: "Volume",
    options: [
      { value: "Litre (L)", label: "Litre (L)" },
      { value: "Millilitre (mL)", label: "Millilitre (mL)" },
      { value: "Kilolitre (kL)", label: "Kilolitre (kL)" },
      { value: "Gallon (gal)", label: "Gallon (gal)" },
    ],
  },
  {
    label: "Length",
    options: [
      { value: "Metre (m)", label: "Metre (m)" },
      { value: "Centimetre (cm)", label: "Centimetre (cm)" },
      { value: "Millimetre (mm)", label: "Millimetre (mm)" },
      { value: "Kilometre (km)", label: "Kilometre (km)" },
      { value: "Foot (ft)", label: "Foot (ft)" },
    ],
  },
  {
    label: "Area",
    options: [
      { value: "Square Metre (m²)", label: "Square Metre (m²)" },
      { value: "Square Foot (ft²)", label: "Square Foot (ft²)" },
    ],
  },
  {
    label: "Packaging",
    options: [
      { value: "Box", label: "Box" },
      { value: "Pack", label: "Pack" },
      { value: "Carton", label: "Carton" },
      { value: "Bag", label: "Bag" },
      { value: "Bottle", label: "Bottle" },
      { value: "Roll", label: "Roll" },
      { value: "Pallet", label: "Pallet" },
      { value: "Bundle", label: "Bundle" },
    ],
  },
];

const STANDARD_UNIT_SET = new Set(
  UNIT_GROUPS.flatMap((group) => group.options.map((opt) => opt.value))
);

export function isStandardUnit(value: string): boolean {
  return STANDARD_UNIT_SET.has(value);
}
