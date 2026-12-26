import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { HeaderBar } from "../components/HeaderBar";
import { useThemeStore } from "../hooks/useTheme";

describe("Theme system", () => {
  beforeEach(() => {
    window.localStorage.clear();
    useThemeStore.getState().setTheme("light");
  });

  it("toggles data-theme between light and dark and persists to localStorage", async () => {
    const user = userEvent.setup();
    render(<HeaderBar />);

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(window.localStorage.getItem("sentinel-theme")).toBe("light");

    const toggle = screen.getByRole("button", { name: /Toggle color theme/i });
    await user.click(toggle);

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(window.localStorage.getItem("sentinel-theme")).toBe("dark");

    await user.click(toggle);

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(window.localStorage.getItem("sentinel-theme")).toBe("light");
  });
});
