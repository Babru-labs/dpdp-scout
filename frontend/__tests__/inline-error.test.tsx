import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { InlineError } from "@/components/shared/InlineError";

describe("InlineError", () => {
  it("renders nothing when message is empty string", () => {
    const { container } = render(<InlineError message="" />);
    expect(container.firstChild).toBeNull();
  });

  it("renders nothing when message is null", () => {
    const { container } = render(<InlineError message={null} />);
    expect(container.firstChild).toBeNull();
  });

  it("renders nothing when message is undefined", () => {
    const { container } = render(<InlineError message={undefined} />);
    expect(container.firstChild).toBeNull();
  });

  it("renders an alert paragraph with the message when set", () => {
    render(<InlineError message="Something went wrong" />);
    const alert = screen.getByRole("alert");
    expect(alert).toBeInTheDocument();
    expect(alert).toHaveTextContent("Something went wrong");
  });

  it("uses text-sm + text-destructive classes (codebase standard)", () => {
    render(<InlineError message="boom" />);
    const alert = screen.getByRole("alert");
    expect(alert.className).toMatch(/text-sm/);
    expect(alert.className).toMatch(/text-destructive/);
  });

  it("merges a caller-supplied className", () => {
    render(<InlineError message="boom" className="mt-4" />);
    const alert = screen.getByRole("alert");
    expect(alert.className).toMatch(/mt-4/);
  });

  it("includes an aria-hidden icon (decorative — message is the alert)", () => {
    const { container } = render(<InlineError message="boom" />);
    const icon = container.querySelector("svg[aria-hidden='true']");
    expect(icon).not.toBeNull();
  });
});
