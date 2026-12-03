; ModuleID = '/tmp/tmpdtp6_f5g'
source_filename = "qat-link"

%Qubit = type opaque
%Result = type opaque

define void @circuit-127() #0 {
entry:
  call void @__quantum__rt__initialize(i8* null)
  call void @__quantum__qis__prepare_x__body(i1 false, %Qubit* null)
  call void @__quantum__qis__z__body(%Qubit* null)
  call void @__quantum__qis__mx__body(%Qubit* null, %Result* null)
  call void @__quantum__rt__array_record_output(i64 1, i8* null)
  ret void
}

declare void @__quantum__rt__initialize(i8*)

declare void @__quantum__qis__reset__body(%Qubit*)

declare void @__quantum__qis__ry__body(double, %Qubit*)

declare void @__quantum__qis__z__body(%Qubit*)

declare void @__quantum__qis__h__body(%Qubit*)

declare void @__quantum__qis__mz__body(%Qubit*, %Result* writeonly) #1

declare void @__quantum__rt__array_record_output(i64, i8*)

declare void @__quantum__qis__prepare_z__body(i1, %Qubit*)

declare void @__quantum__qis__prepare_x__body(i1, %Qubit*)

declare void @__quantum__qis__mx__body(%Qubit*, %Result*)

attributes #0 = { "entry_point" "maxQubitIndex"="0" "maxResultIndex"="0" "required_num_qubits"="1" "required_num_results"="1" "output_labeling_schema" "qir_profiles"="custom" "requiredQubits"="1" "requiredResults"="1" }
attributes #1 = { "irreversible" }

!llvm.module.flags = !{!0, !1, !2, !3}

!0 = !{i32 1, !"qir_major_version", i32 1}
!1 = !{i32 7, !"qir_minor_version", i32 0}
!2 = !{i32 1, !"dynamic_qubit_management", i1 false}
!3 = !{i32 1, !"dynamic_result_management", i1 false}
