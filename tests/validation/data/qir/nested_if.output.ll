; c = QuantumCircuit(3, 3)
; c.initialize('0', 0)
; c.initialize('1', 1)
; c.initialize('1', 2)
; c.measure(1, 1)
; c.measure(2, 2)
; with c.if_test((c.clbits[1], 1)), c.if_test((c.clbits[2], 1)):
;     c.x(0)
; c.measure(0, 0)
; Output of the QAT transpilation for EMU:40Q:LOGICAL_NOISELESS.
; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque
%Result = type opaque

define void @circuit-108() #0 {
entry:
  call void @__quantum__qis__prepare_z__body(i1 false, %Qubit* null)
  call void @__quantum__qis__prepare_z__body(i1 true, %Qubit* nonnull inttoptr (i64 1 to %Qubit*))
  call void @__quantum__qis__prepare_z__body(i1 true, %Qubit* nonnull inttoptr (i64 2 to %Qubit*))
  call void @__quantum__qis__mz__body(%Qubit* nonnull inttoptr (i64 1 to %Qubit*), %Result* nonnull inttoptr (i64 1 to %Result*))
  call void @__quantum__qis__mz__body(%Qubit* nonnull inttoptr (i64 2 to %Qubit*), %Result* nonnull inttoptr (i64 2 to %Result*))
  %0 = call i1 @__quantum__qis__read_result__body(%Result* nonnull inttoptr (i64 1 to %Result*))
  br i1 %0, label %then, label %continue

then:                                             ; preds = %entry
  %1 = call i1 @__quantum__qis__read_result__body(%Result* nonnull inttoptr (i64 2 to %Result*))
  br i1 %1, label %then1, label %continue

continue:                                         ; preds = %then1, %then, %entry
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)
  call void @__quantum__rt__array_record_output(i64 3, i8* null)
  ret void

then1:                                            ; preds = %then
  call void @__quantum__qis__x__body(%Qubit* null)
  br label %continue
}

declare void @__quantum__qis__prepare_z__body(i1, %Qubit*)

declare void @__quantum__qis__mz__body(%Qubit*, %Result* writeonly) #1

declare i1 @__quantum__qis__read_result__body(%Result*)

declare void @__quantum__rt__array_record_output(i64, i8*)

declare void @__quantum__qis__x__body(%Qubit*)

attributes #0 = { "entry_point" "output_labeling_schema" "qir_profiles"="custom" "required_num_qubits"="3" "required_num_results"="3" }
attributes #1 = { "irreversible" }

!llvm.module.flags = !{!0, !1, !2, !3}

!0 = !{i32 1, !"qir_major_version", i32 1}
!1 = !{i32 7, !"qir_minor_version", i32 0}
!2 = !{i32 1, !"dynamic_qubit_management", i1 false}
!3 = !{i32 1, !"dynamic_result_management", i1 false}
