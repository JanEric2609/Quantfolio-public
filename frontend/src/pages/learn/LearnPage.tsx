import { useState } from "react";
import { GraduationCap } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { HowItWorks } from "./HowItWorks";
import { loadProgress, saveProgress, type LearnState } from "./progress";
import { BetaLesson, ReturnsLesson, VolatilityLesson } from "./lessons";
import { EProcessLesson, MonteCarloLesson, MultipleTestingLesson, NeweyWestLesson, ShrinkageLesson, TStatLesson, TaxLesson, WalkForwardLesson } from "./lessons2";
import { CrashGuard, HitRate, Ladder, LongRun, MonthlyPlanStation, TaxStation, WhereMyMoney, WhyOnList } from "./stations";

const LESSONS = [ReturnsLesson, VolatilityLesson, BetaLesson, TStatLesson, NeweyWestLesson, MultipleTestingLesson, WalkForwardLesson, EProcessLesson, ShrinkageLesson, MonteCarloLesson, TaxLesson];
const STATIONS = [WhereMyMoney, MonthlyPlanStation, LongRun, WhyOnList, HitRate, Ladder, CrashGuard, TaxStation];

/** Learn how Quantfolio decides by doing it on your own data: answer first, then see the live figure. */
export function LearnPage() {
  const [state, setState] = useState<LearnState>(loadProgress);
  const onAnswer = (id: string, value: number) => {
    const next = { ...state, answers: { ...state.answers, [id]: value }, done: { ...state.done, [id]: true } };
    setState(next);
    saveProgress(next);
  };
  const answered = Object.keys(state.done).length;
  return (
    <div className="space-y-5">
      <PageHeader title="Learn" subtitle="How Quantfolio works, then try it on your own data."
        icon={<GraduationCap className="h-6 w-6" />} />
      <HowItWorks />
      <h2 className="text-sm font-semibold uppercase tracking-wider text-text-primary">Try it on your own data</h2>
      <p className="text-xs text-text-muted" data-testid="learn-progress">{answered} answered. Saved in this browser only.</p>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {STATIONS.map((S, i) => <S key={i} state={state} onAnswer={onAnswer} />)}
      </div>
      <details className="rounded-lg border border-border bg-surface p-4">
        <summary className="cursor-pointer text-sm font-semibold text-text-primary">Go deeper: the maths behind the numbers (11 lessons)</summary>
        <div className="mt-4 space-y-4">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {LESSONS.map((L, i) => <L key={i} state={state} onAnswer={onAnswer} />)}
      </div>
        </div>
      </details>
    </div>
  );
}
