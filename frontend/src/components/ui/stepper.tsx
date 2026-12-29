"use client";

import { CheckIcon } from "lucide-react";
import { createContext, useContext, useState, type ComponentProps } from "react";
import { cn } from "@/lib/utils";

// shadcn 스테퍼를 SlotAgent 색 변수(--brand, --line, --muted, --card, --ink)에 맞춘 것.
// 사이트에는 shadcn 색 토큰(primary, muted 등)이 없어서 CSS 변수를 직접 쓴다.

type StepperOrientation = "horizontal" | "vertical";
type StepperState = "complete" | "current" | "upcoming";

interface StepperLabels {
  /** 끝난 단계의 번호 뒤에 읽는 말. */
  complete: string;
  /** 지금 단계의 번호 뒤에 읽는 말. */
  current: string;
  /** 아직 가지 않은 단계의 번호 뒤에 읽는 말. 빈 문자열이면 읽지 않는다. */
  upcoming: string;
}

const defaultLabels: StepperLabels = { complete: "완료", current: "지금 단계", upcoming: "" };

interface StepperContextValue {
  value: number;
  setValue: (value: number) => void;
  orientation: StepperOrientation;
  linear: boolean;
  labels: StepperLabels;
}

const StepperContext = createContext<StepperContextValue | null>(null);

function useStepper(part: string) {
  const context = useContext(StepperContext);
  if (!context) throw new Error(`${part} must be used inside <Stepper>.`);
  return context;
}

interface StepperItemContextValue { step: number; state: StepperState }

const StepperItemContext = createContext<StepperItemContextValue | null>(null);

function useStepperItem(part: string) {
  const context = useContext(StepperItemContext);
  if (!context) throw new Error(`${part} must be used inside <StepperItem>.`);
  return context;
}

/** StepperTrigger 안에서는 표시 동그라미 대신 버튼이 aria-current 를 가진다. */
const StepperTriggerContext = createContext(false);

interface StepperProps extends Omit<ComponentProps<"nav">, "defaultValue"> {
  /** 지금 단계(0부터). 그 앞 단계는 완료로 본다. */
  value?: number;
  defaultValue?: number;
  /** StepperTrigger 를 눌렀을 때 그 단계 번호로 불린다. */
  onValueChange?: (value: number) => void;
  orientation?: StepperOrientation;
  /** true(기본)면 아직 가지 않은 단계의 버튼은 누를 수 없다. */
  linear?: boolean;
  /** <nav> 의 이름. */
  label?: string;
  labels?: Partial<StepperLabels>;
}

function Stepper({ value: valueProp, defaultValue = 0, onValueChange, orientation = "horizontal", linear = true, label = "진행 단계", labels: labelsProp, className, children, ...props }: StepperProps) {
  const [internal, setInternal] = useState(defaultValue);
  const value = valueProp ?? internal;
  const setValue = (next: number) => {
    if (valueProp === undefined) setInternal(next);
    onValueChange?.(next);
  };
  const labels = { ...defaultLabels, ...labelsProp };
  return (
    <nav data-slot="stepper" data-orientation={orientation} aria-label={label} className={className} {...props}>
      <ol data-slot="stepper-list" data-orientation={orientation} className={cn("m-0 flex w-full list-none p-0", orientation === "vertical" ? "flex-col" : "items-center gap-1.5 sm:gap-3")}>
        <StepperContext.Provider value={{ value, setValue, orientation, linear, labels }}>{children}</StepperContext.Provider>
      </ol>
    </nav>
  );
}

interface StepperItemProps extends ComponentProps<"li"> {
  /** 이 단계의 번호(0부터). */
  step: number;
}

/** 한 단계. 상태는 data-state: complete, current, upcoming. */
function StepperItem({ step, className, ...props }: StepperItemProps) {
  const { value, orientation } = useStepper("StepperItem");
  const state: StepperState = step < value ? "complete" : step === value ? "current" : "upcoming";
  return (
    <StepperItemContext.Provider value={{ step, state }}>
      <li
        data-slot="stepper-item"
        data-state={state}
        data-orientation={orientation}
        className={cn(
          "group/stepper-item",
          orientation === "vertical"
            ? "relative flex flex-col pb-6 last:pb-0"
            : "flex items-center gap-1.5 sm:gap-3 [&:not(:last-child)]:flex-1 max-sm:[&:not(:last-child)]:flex-auto",
          orientation === "horizontal" && state === "current" && "min-w-0",
          className,
        )}
        {...props}
      />
    </StepperItemContext.Provider>
  );
}

/** 그 단계로 가는 버튼. linear 일 때 아직 가지 않은 단계는 비활성. disabled 로 어떤 단계든 잠글 수 있다. */
function StepperTrigger({ className, disabled, onClick, type = "button", ...props }: ComponentProps<"button">) {
  const { setValue, linear } = useStepper("StepperTrigger");
  const { step, state } = useStepperItem("StepperTrigger");
  return (
    <StepperTriggerContext.Provider value={true}>
      <button
        data-slot="stepper-trigger"
        data-state={state}
        type={type}
        aria-current={state === "current" ? "step" : undefined}
        disabled={disabled ?? (linear && state === "upcoming")}
        onClick={(event) => {
          onClick?.(event);
          if (!event.defaultPrevented) setValue(step);
        }}
        className={cn(
          "inline-flex min-w-0 cursor-pointer items-center gap-2.5 rounded-lg border-0 bg-transparent p-1 text-left max-sm:p-0",
          "transition-[color,box-shadow] outline-none motion-reduce:transition-none",
          "focus-visible:shadow-[0_0_0_3px_var(--brandSoft),0_0_0_5px_var(--brand)]",
          "disabled:cursor-not-allowed",
          className,
        )}
        {...props}
      />
    </StepperTriggerContext.Provider>
  );
}

/** 번호가 든 동그라미. 끝난 단계는 체크 표시. children 을 주면 번호 대신 보여 준다. */
function StepperIndicator({ className, children, ...props }: ComponentProps<"span">) {
  const { labels } = useStepper("StepperIndicator");
  const { step, state } = useStepperItem("StepperIndicator");
  const inTrigger = useContext(StepperTriggerContext);
  const stateLabel = labels[state];
  return (
    <span
      data-slot="stepper-indicator"
      data-state={state}
      aria-current={!inTrigger && state === "current" ? "step" : undefined}
      className={cn(
        "flex size-8 shrink-0 items-center justify-center rounded-full border-2 text-[13px] font-semibold max-[760px]:size-7 max-[760px]:text-xs",
        "transition-[color,background-color,border-color,box-shadow] duration-300 motion-reduce:transition-none",
        "data-[state=upcoming]:border-[var(--line)] data-[state=upcoming]:bg-[var(--card)] data-[state=upcoming]:text-[var(--muted)]",
        "data-[state=current]:border-[var(--brand)] data-[state=current]:bg-[var(--card)] data-[state=current]:text-[var(--brand)] data-[state=current]:shadow-[0_0_0_4px_var(--brandSoft)]",
        "data-[state=complete]:border-[var(--brand)] data-[state=complete]:bg-[var(--brand)] data-[state=complete]:text-[var(--card)]",
        "[&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
        className,
      )}
      {...props}
    >
      {state === "complete" ? (
        <>
          <CheckIcon aria-hidden="true" strokeWidth={3} />
          <span className="sr-only">{children ?? step + 1}</span>
        </>
      ) : (
        (children ?? step + 1)
      )}
      {stateLabel ? <span className="sr-only">{`, ${stateLabel}, `}</span> : null}
    </span>
  );
}

/** 단계 이름. 가로 스테퍼의 좁은 화면에서는 지금 단계만 이름을 보여 준다(나머지는 낭독기에 남는다). */
function StepperTitle({ className, ...props }: ComponentProps<"span">) {
  const stepper = useContext(StepperContext);
  const item = useContext(StepperItemContext);
  const horizontal = stepper?.orientation === "horizontal" && item !== null;
  return (
    <span
      data-slot="stepper-title"
      className={cn(
        "block text-sm whitespace-nowrap transition-colors duration-300 motion-reduce:transition-none",
        "text-[var(--ink2)] group-data-[state=upcoming]/stepper-item:text-[var(--muted)] group-data-[state=current]/stepper-item:font-semibold group-data-[state=current]/stepper-item:text-[var(--brand)]",
        horizontal && (item.state === "current" ? "max-sm:truncate" : "max-sm:sr-only"),
        className,
      )}
      {...props}
    />
  );
}

function StepperDescription({ className, ...props }: ComponentProps<"span">) {
  return <span data-slot="stepper-description" className={cn("block text-xs text-[var(--muted)]", className)} {...props} />;
}

/**
 * 다음 단계로 가는 선. 이 단계가 끝나면 왼쪽부터 브랜드 색으로 차오른다.
 * 꾸밈이라 낭독기에서 숨기고, 마지막 단계에서는 그리지 않는다.
 */
function StepperSeparator({ className, ...props }: ComponentProps<"span">) {
  const { orientation } = useStepper("StepperSeparator");
  return (
    <span
      data-slot="stepper-separator"
      data-orientation={orientation}
      aria-hidden="true"
      className={cn(
        "relative block shrink-0 overflow-hidden rounded-full bg-[var(--line)] group-last/stepper-item:hidden",
        "after:absolute after:inset-0 after:rounded-full after:bg-[var(--brand)] after:content-['']",
        "after:transition-transform after:duration-500 after:ease-out motion-reduce:after:transition-none",
        orientation === "vertical"
          ? "absolute top-10 bottom-2 left-[calc(1rem-1px)] w-0.5 after:origin-top after:scale-y-0 group-data-[state=complete]/stepper-item:after:scale-y-100"
          : "h-0.5 min-w-2 flex-1 sm:min-w-4 after:origin-left after:scale-x-0 group-data-[state=complete]/stepper-item:after:scale-x-100",
        className,
      )}
      {...props}
    />
  );
}

export {
  Stepper,
  StepperDescription,
  StepperIndicator,
  StepperItem,
  StepperSeparator,
  StepperTitle,
  StepperTrigger,
  type StepperItemProps,
  type StepperLabels,
  type StepperOrientation,
  type StepperProps,
  type StepperState,
};

export default Stepper;
