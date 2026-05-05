import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import LoginPage from "@/app/login/page";
import SignupPage from "@/app/signup/page";
import ForgotPasswordPage from "@/app/forgot-password/page";

// Mock next/navigation hooks used by the pages.
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/login",
}));

// vi.mock factories are hoisted above any top-level statements, so
// mock subjects must be created via vi.hoisted(...) to be in scope.
const { mockApi, refetch } = vi.hoisted(() => ({
  mockApi: {
    auth: {
      login: vi.fn(),
      register: vi.fn(),
      forgotPassword: vi.fn(),
    },
  },
  refetch: vi.fn(),
}));

vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => ({
    user: null,
    isLoading: false,
    isAuthenticated: false,
    refetch,
    logout: vi.fn(),
  }),
}));

vi.mock("@/lib/api", () => {
  // ApiError is referenced by authErrorMessage which the login form
  // calls in its catch handler. Re-export so `instanceof ApiError`
  // keeps working at the call site.
  class ApiError extends Error {
    status: number;
    body: string;
    constructor(status: number, body: string) {
      super(`${status}: ${body}`);
      this.name = "ApiError";
      this.status = status;
      this.body = body;
    }
  }
  return {
    api: mockApi,
    API_BASE: "http://localhost:8000",
    ApiError,
  };
});

beforeEach(() => {
  vi.clearAllMocks();
});

describe("LoginPage", () => {
  it("renders email + password fields", () => {
    render(<LoginPage />);
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
  });

  it("submits credentials and refetches user on success", async () => {
    mockApi.auth.login.mockResolvedValueOnce(undefined);
    render(<LoginPage />);
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "alice@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "alice-secret-99" },
    });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => {
      expect(mockApi.auth.login).toHaveBeenCalledWith(
        "alice@example.com",
        "alice-secret-99"
      );
      expect(refetch).toHaveBeenCalled();
    });
  });

  it("shows an error when login fails", async () => {
    // Use ApiError(401) so authErrorMessage maps it to the expected
    // "Invalid email or password." copy. (Plain Error would surface
    // as "Unexpected error" — that's the whole point of Prompt 7's
    // login-error UX fix.)
    const { ApiError } = await import("@/lib/api");
    mockApi.auth.login.mockRejectedValueOnce(new ApiError(401, "Unauthorized"));
    render(<LoginPage />);
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "x@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrong-pass" },
    });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByText(/invalid email or password/i)).toBeInTheDocument();
  });
});

describe("SignupPage", () => {
  it("renders the form fields", () => {
    render(<SignupPage />);
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
    expect(screen.getByLabelText("Name (optional)")).toBeInTheDocument();
  });

  it("registers then auto-logs-in on submit", async () => {
    mockApi.auth.register.mockResolvedValueOnce({});
    mockApi.auth.login.mockResolvedValueOnce(undefined);
    render(<SignupPage />);
    fireEvent.change(screen.getByLabelText("Name (optional)"), {
      target: { value: "Carol" },
    });
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "carol@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "carol-secret-99" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));
    await waitFor(() => {
      expect(mockApi.auth.register).toHaveBeenCalledWith({
        email: "carol@example.com",
        password: "carol-secret-99",
        name: "Carol",
      });
      expect(mockApi.auth.login).toHaveBeenCalled();
    });
  });
});

describe("ForgotPasswordPage", () => {
  it("shows a confirmation message after submit", async () => {
    mockApi.auth.forgotPassword.mockResolvedValueOnce(undefined);
    render(<ForgotPasswordPage />);
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "bob@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send reset link/i }));
    expect(
      await screen.findByText(/reset link is on its way/i)
    ).toBeInTheDocument();
  });
});
