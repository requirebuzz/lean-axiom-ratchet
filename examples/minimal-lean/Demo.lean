namespace Demo

-- Deliberate, incomplete declaration for illustrating the debt policy.
theorem unfinished : True := by
  sorry

theorem inherited : True := unfinished

theorem clean : True := True.intro

end Demo
