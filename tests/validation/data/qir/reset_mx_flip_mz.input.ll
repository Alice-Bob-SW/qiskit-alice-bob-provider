; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque
%Result = type opaque

define void @main() #0 {
entry:
  call void @__quantum__qis__reset__body(%Qubit* null)
  call void @__quantum__qis__mx__body(%Qubit* null, %Result* null)
  call void @__quantum__qis__flip__body(%Result* null)
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* inttoptr (i64 1 to %Result*))
  ret void
}

declare void @__quantum__qis__reset__body(%Qubit*)

declare void @__quantum__qis__mx__body(%Qubit*, %Result*)

declare void @__quantum__qis__mz__body(%Qubit*, %Result*)

declare void @__quantum__qis__flip__body(%Result*)

attributes #0 = { "entry_point" "maxQubitIndex"="0" "maxResultIndex"="1" "requiredQubits"="1" "requiredResults"="2" }
