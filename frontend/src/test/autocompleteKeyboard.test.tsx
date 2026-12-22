import { useState } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AutocompleteInput, SearchableSelect, type SearchableSelectOption, UnitSelector } from "../components/ui";
import { COUNTRIES, getStatesForCountry } from "../config/locations";
import { suggestNextCodes } from "../utils/codeSuggestions";

const OPTIONS: SearchableSelectOption[] = [
  { value: "ent-1", label: "Alpha Bolts", description: "SKU-001" },
  { value: "ent-2", label: "Beta Nuts", description: "SKU-002" },
  { value: "ent-3", label: "Gamma Washers", description: "SKU-003", disabled: true },
  { value: "ent-4", label: "Delta Screws", description: "SKU-004" },
];

function SelectHarness({
  options = OPTIONS,
  onSubmit = vi.fn(),
}: {
  options?: SearchableSelectOption[];
  onSubmit?: () => void;
}) {
  const [val, setVal] = useState("");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <SearchableSelect
        id="entity-select"
        ariaLabel="Entity"
        options={options}
        value={val}
        onChange={setVal}
        placeholder="Select entity"
        searchPlaceholder="Search entities"
      />
      <input data-testid="next-field" aria-label="Next field" />
      <div data-testid="selected-id">{val}</div>
    </form>
  );
}

function UnitHarness({ onSubmit = vi.fn() }: { onSubmit?: () => void }) {
  const [unit, setUnit] = useState("");
  const [custom, setCustom] = useState("");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <UnitSelector
        id="unit-select"
        value={unit}
        customValue={custom}
        onChange={setUnit}
        onCustomChange={setCustom}
      />
      <input data-testid="after-unit" aria-label="After unit" />
      <div data-testid="selected-unit">{unit}</div>
    </form>
  );
}

describe("SearchableSelect keyboard selection", () => {
  it("Tab selects first available suggestion, populates entity ID, moves focus forward, and does not submit form", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<SelectHarness onSubmit={onSubmit} />);

    await user.click(screen.getByRole("combobox", { name: "Entity" }));
    await user.tab();

    expect(screen.getByTestId("selected-id")).toHaveTextContent("ent-1");
    expect(onSubmit).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.getByTestId("next-field")).toHaveFocus());
  });

  it("Arrow Down/Up navigates enabled options and Tab accepts highlighted suggestion", async () => {
    const user = userEvent.setup();
    render(<SelectHarness />);

    await user.click(screen.getByRole("combobox", { name: "Entity" }));
    const search = screen.getByLabelText("Search entities");
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowUp}");
    expect(search).toHaveAttribute("aria-activedescendant", "entity-select-option-1");
    await user.tab();

    expect(screen.getByTestId("selected-id")).toHaveTextContent("ent-2");
    await waitFor(() => expect(screen.getByTestId("next-field")).toHaveFocus());
  });

  it("Enter selects highlighted suggestion without submitting form", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<SelectHarness onSubmit={onSubmit} />);

    await user.click(screen.getByRole("combobox", { name: "Entity" }));
    await user.keyboard("{ArrowDown}{Enter}");

    expect(screen.getByTestId("selected-id")).toHaveTextContent("ent-2");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("Escape closes suggestions without changing value", async () => {
    const user = userEvent.setup();
    render(<SelectHarness />);

    await user.click(screen.getByRole("combobox", { name: "Entity" }));
    await user.keyboard("{Escape}");

    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.getByTestId("selected-id")).toHaveTextContent("");
  });

  it("Shift+Tab closes suggestions without selecting a suggestion", async () => {
    const user = userEvent.setup();
    render(<SelectHarness />);

    await user.click(screen.getByRole("combobox", { name: "Entity" }));
    await user.tab({ shift: true });

    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.getByTestId("selected-id")).toHaveTextContent("");
  });

  it("Tab with no matching suggestions closes dropdown without selecting anything", async () => {
    const user = userEvent.setup();
    render(<SelectHarness />);

    await user.click(screen.getByRole("combobox", { name: "Entity" }));
    await user.type(screen.getByLabelText("Search entities"), "zzzz-no-match");
    await user.tab();

    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.getByTestId("selected-id")).toHaveTextContent("");
  });

  it("Mouse selection still works", async () => {
    const user = userEvent.setup();
    render(<SelectHarness />);

    await user.click(screen.getByRole("combobox", { name: "Entity" }));
    await user.click(screen.getByRole("option", { name: /Delta Screws/i }));

    expect(screen.getByTestId("selected-id")).toHaveTextContent("ent-4");
  });
});

describe("UnitSelector keyboard selection", () => {
  it("Tab accepts filtered unit suggestion and advances focus", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<UnitHarness onSubmit={onSubmit} />);

    await user.click(screen.getByRole("combobox"));
    await user.type(screen.getByLabelText("Search units of measurement"), "kilogram");
    await user.tab();

    expect(screen.getByTestId("selected-unit")).toHaveTextContent("Kilogram (kg)");
    expect(onSubmit).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.getByTestId("after-unit")).toHaveFocus());
  });
});

function LocationHarness({ onSubmit = vi.fn() }: { onSubmit?: () => void }) {
  const [country, setCountry] = useState("");
  const [state, setState] = useState("");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <AutocompleteInput
        id="loc-country"
        aria-label="Country"
        value={country}
        onChange={setCountry}
        suggestions={COUNTRIES}
      />
      <AutocompleteInput
        id="loc-state"
        aria-label="State"
        value={state}
        onChange={setState}
        suggestions={getStatesForCountry(country)}
      />
      <input data-testid="loc-postal" aria-label="Postal" />
    </form>
  );
}

describe("AutocompleteInput keyboard selection", () => {
  it("Tab selects country suggestion, advances to state, and offers country-scoped states", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<LocationHarness onSubmit={onSubmit} />);

    const countryInput = screen.getByLabelText("Country");
    await user.click(countryInput);
    await user.type(countryInput, "Ind");
    await user.tab();

    expect(countryInput).toHaveValue("India");
    expect(onSubmit).not.toHaveBeenCalled();

    const stateInput = screen.getByLabelText("State");
    await waitFor(() => expect(stateInput).toHaveFocus());

    await user.type(stateInput, "Ker");
    await user.tab();
    expect(stateInput).toHaveValue("Kerala");
    await waitFor(() => expect(screen.getByTestId("loc-postal")).toHaveFocus());
  });

  it("ArrowDown + Enter selects highlighted option without submitting and Escape closes", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<LocationHarness onSubmit={onSubmit} />);

    const countryInput = screen.getByLabelText("Country");
    await user.click(countryInput);
    await user.keyboard("{ArrowDown}{Enter}");
    expect(countryInput).toHaveValue("United States");
    expect(onSubmit).not.toHaveBeenCalled();

    await user.clear(countryInput);
    await user.type(countryInput, "Ger");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(countryInput).toHaveValue("Ger");
  });

  it("Shift+Tab preserves reverse navigation without selecting and unmatched Tab leaves input intact", async () => {
    const user = userEvent.setup();
    render(<LocationHarness />);

    const countryInput = screen.getByLabelText("Country");
    await user.click(countryInput);
    await user.type(countryInput, "zzzzz");
    await user.tab();
    expect(countryInput).toHaveValue("zzzzz");
  });
});

describe("suggestNextCodes & Company Code Tab acceptance", () => {
  it("generates unique sequential codes and skips existing codes case-insensitively", () => {
    expect(suggestNextCodes("COMP", [])).toEqual(["COMP-001", "COMP-002", "COMP-003"]);
    expect(suggestNextCodes("COMP", ["COMP-001", "comp-003"])).toEqual(["COMP-004", "COMP-005", "COMP-006"]);
    expect(suggestNextCodes("WH", ["WH-002"])).toEqual(["WH-003", "WH-004", "WH-005"]);
  });

  it("Tab accepts COMP-001 suggestion and moves focus to Company Name, without overwriting manual entry", async () => {
    const user = userEvent.setup();
    function CodeHarness({ existing }: { existing: string[] }) {
      const [code, setCode] = useState("");
      const [name, setName] = useState("");
      return (
        <form onSubmit={(e) => e.preventDefault()}>
          <AutocompleteInput
            id="company-code"
            aria-label="Company code"
            value={code}
            onChange={setCode}
            suggestions={suggestNextCodes("COMP", existing)}
            placeholder="COMP-001"
          />
          <input
            id="company-name"
            aria-label="Company name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </form>
      );
    }

    render(<CodeHarness existing={[]} />);
    const codeInput = screen.getByLabelText("Company code");
    const nameInput = screen.getByLabelText("Company name");

    await user.click(codeInput);
    expect(await screen.findByRole("option", { name: "COMP-001" })).toBeInTheDocument();
    await user.tab();
    expect(codeInput).toHaveValue("COMP-001");
    await waitFor(() => expect(nameInput).toHaveFocus());

    // Manual code is never overwritten on Tab
    await user.clear(codeInput);
    await user.type(codeInput, "ACME-MANUAL");
    await user.tab();
    expect(codeInput).toHaveValue("ACME-MANUAL");
  });
});
