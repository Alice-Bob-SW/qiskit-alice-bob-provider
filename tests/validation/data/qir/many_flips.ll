; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque
%Result = type opaque

define void @main() #0 {
entry:
  call void @__quantum__qis__prepare_z__body(i1 true, %Qubit* null)
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)
  call void @__quantum__qis__flip__body(%Result* null)
  call void @__quantum__qis__mx__body(%Qubit* null, %Result* null)
  call void @__quantum__qis__flip__body(%Result* null)
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* inttoptr (i64 1 to %Result*))
  call void @__quantum__qis__flip__body(%Result* null)
  call void @__quantum__qis__flip__body(%Result* null)
  call void @__quantum__qis__flip__body(%Result* inttoptr (i64 1 to %Result*))
  call void @__quantum__qis__mx__body(%Qubit* null, %Result* inttoptr (i64 2 to %Result*))
  ret void
}

declare void @__quantum__qis__prepare_z__body(i1, %Qubit*)

declare void @__quantum__qis__mz__body(%Qubit*, %Result*)

declare void @__quantum__qis__mx__body(%Qubit*, %Result*)

declare void @__quantum__qis__flip__body(%Result*)

attributes #0 = { "entry_point" "maxQubitIndex"="0" "maxResultIndex"="2" "requiredQubits"="1" "requiredResults"="3" }
