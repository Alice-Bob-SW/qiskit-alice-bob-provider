; c = QuantumCircuit(1, 2)
; c.initialize('1', 0)
; c.measure(0, 0)
; with c.if_test((c.clbits[0], 1)):
;     c.initialize('+', 0)
; c.measure_x(0, 1)
; Output of the QAT transpilation: the empty else block is removed.
; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque
%Result = type opaque

define void @circuit-830() #0 {
entry:
  call void @__quantum__qis__prepare_z__body(i1 true, %Qubit* null)
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  br i1 %0, label %then, label %continue

then:                                             ; preds = %entry
  call void @__quantum__qis__prepare_x__body(i1 false, %Qubit* null)
  br label %continue

continue:                                         ; preds = %then, %entry
  call void @__quantum__qis__mx__body(%Qubit* null, %Result* nonnull inttoptr (i64 1 to %Result*))
  call void @__quantum__rt__array_record_output(i64 2, i8* null)
  ret void
}

declare void @__quantum__qis__prepare_z__body(i1, %Qubit*)

declare void @__quantum__qis__mz__body(%Qubit*, %Result* writeonly) #1

declare i1 @__quantum__qis__read_result__body(%Result*)

declare void @__quantum__qis__prepare_x__body(i1, %Qubit*)

declare void @__quantum__qis__mx__body(%Qubit*, %Result*)

declare void @__quantum__rt__array_record_output(i64, i8*)

attributes #0 = { "entry_point" "output_labeling_schema" "qir_profiles"="custom" "required_num_qubits"="1" "required_num_results"="2" }
attributes #1 = { "irreversible" }

!llvm.module.flags = !{!0, !1, !2, !3}

!0 = !{i32 1, !"qir_major_version", i32 1}
!1 = !{i32 7, !"qir_minor_version", i32 0}
!2 = !{i32 1, !"dynamic_qubit_management", i1 false}
!3 = !{i32 1, !"dynamic_result_management", i1 false}