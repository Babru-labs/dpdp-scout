"use client";

import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { StepIndicator } from "./StepIndicator";
import { Step1NameRegion } from "./Step1NameRegion";
import { Step2Deploy } from "./Step2Deploy";
import { Step3Verify } from "./Step3Verify";
import { Step4Success } from "./Step4Success";

type WizardStep = 1 | 2 | 3 | 4;

export type WizardData = {
  name: string;
  region: string;
  connectionId: string | null;
  externalId: string | null;
  launchStackUrl: string | null;
  cloudformationUrl: string | null;
};

export type ResumeData = {
  connectionId: string;
  externalId: string;
  name: string;
  region: string;
  launchStackUrl: string | null;
  cloudformationUrl: string;
  startAtStep?: WizardStep;
};

type Props = {
  resumeConnection?: ResumeData | null;
  onClose: () => void;
  onScanStarted?: (scanId: string) => void;
};

export function ConnectWizard({ resumeConnection, onClose, onScanStarted }: Props) {
  const [step, setStep] = useState<WizardStep>(resumeConnection?.startAtStep ?? (resumeConnection ? 2 : 1));
  const [wizardData, setWizardData] = useState<WizardData>({
    name: resumeConnection?.name ?? "",
    region: resumeConnection?.region ?? "ap-south-1",
    connectionId: resumeConnection?.connectionId ?? null,
    externalId: resumeConnection?.externalId ?? null,
    launchStackUrl: resumeConnection?.launchStackUrl ?? null,
    cloudformationUrl: resumeConnection?.cloudformationUrl ?? null,
  });
  const [showConfirmClose, setShowConfirmClose] = useState(false);

  const stepRef = useRef(step);
  const hasConnectionRef = useRef(!!wizardData.connectionId);

  useEffect(() => {
    stepRef.current = step;
  }, [step]);

  useEffect(() => {
    hasConnectionRef.current = !!wizardData.connectionId;
  }, [wizardData.connectionId]);

  // Intercept browser back button
  useEffect(() => {
    window.history.pushState({ wizard: true }, "");
    const onPopState = () => {
      window.history.pushState({ wizard: true }, "");
      if (stepRef.current === 4) {
        onClose();
      } else {
        setShowConfirmClose(true);
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [onClose]);

  // ESC key
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (stepRef.current === 4) {
        onClose();
      } else if (stepRef.current === 1 && !hasConnectionRef.current) {
        onClose();
      } else {
        setShowConfirmClose(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  // Scroll lock while open
  useEffect(() => {
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = "";
    };
  }, []);

  function handleXButton() {
    if (step === 4) {
      onClose();
    } else if (step === 1 && !wizardData.connectionId) {
      onClose();
    } else {
      setShowConfirmClose(true);
    }
  }

  function handleOverlayClick(e: React.MouseEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement) === e.currentTarget) {
      if (step === 4) {
        onClose();
      } else {
        setShowConfirmClose(true);
      }
    }
  }

  function handleStep1Complete(data: {
    name: string;
    region: string;
    connectionId: string;
    externalId: string;
    launchStackUrl: string | null;
    cloudformationUrl: string;
  }) {
    setWizardData({
      name: data.name,
      region: data.region,
      connectionId: data.connectionId,
      externalId: data.externalId,
      launchStackUrl: data.launchStackUrl,
      cloudformationUrl: data.cloudformationUrl,
    });
    setStep(2);
  }

  const hasCreatedConnection = !!wizardData.connectionId;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={handleOverlayClick}
    >
      <div className="relative w-full max-w-xl rounded-lg border border-border bg-card shadow-xl">
        {/* Header — step indicator + close */}
        <div className="flex items-center justify-between border-b border-border px-6 py-4">
          <StepIndicator current={step} />
          <button
            onClick={handleXButton}
            className="rounded p-1 text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            aria-label="Close"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Step content */}
        <div className="px-6 py-6">
          {step === 1 && (
            <Step1NameRegion
              initialName={wizardData.name}
              initialRegion={wizardData.region}
              alreadyCreated={hasCreatedConnection}
              onComplete={handleStep1Complete}
              onCancel={() => {
                if (!hasCreatedConnection) {
                  onClose();
                } else {
                  setShowConfirmClose(true);
                }
              }}
            />
          )}
          {step === 2 && wizardData.connectionId && wizardData.externalId && (
            <Step2Deploy
              data={{
                name: wizardData.name,
                region: wizardData.region,
                connectionId: wizardData.connectionId,
                externalId: wizardData.externalId,
                launchStackUrl: wizardData.launchStackUrl,
                cloudformationUrl: wizardData.cloudformationUrl ?? "",
              }}
              onContinue={() => setStep(3)}
              onBack={() => setStep(1)}
            />
          )}
          {step === 3 && wizardData.connectionId && (
            <Step3Verify
              data={{
                connectionId: wizardData.connectionId,
                externalId: wizardData.externalId ?? "",
              }}
              onVerified={() => setStep(4)}
              onBack={() => setStep(2)}
              onCancel={() => setShowConfirmClose(true)}
            />
          )}
          {step === 4 && wizardData.connectionId && (
            <Step4Success
              data={{
                connectionId: wizardData.connectionId,
                name: wizardData.name,
              }}
              onScanStarted={onScanStarted}
              onDone={onClose}
            />
          )}
        </div>

        {/* Confirm-close overlay */}
        {showConfirmClose && (
          <div className="absolute inset-0 z-10 flex items-center justify-center rounded-lg bg-card/96 p-6">
            <div className="max-w-xs text-center">
              <p className="text-sm font-semibold text-foreground">Cancel setup?</p>
              <p className="mt-2 text-xs text-muted-foreground">
                {hasCreatedConnection
                  ? "This connection will remain in your list as 'pending' and you can complete verification later."
                  : "Your progress will be lost."}
              </p>
              <div className="mt-5 flex justify-center gap-3">
                <button
                  onClick={() => setShowConfirmClose(false)}
                  className="rounded border border-border bg-background px-4 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
                >
                  Continue setup
                </button>
                <button
                  onClick={onClose}
                  className="rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
                >
                  Yes, cancel setup
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
