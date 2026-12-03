; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque
%Result = type opaque

define void @main() #0 {
entry:
  call void @__quantum__qis__prepare_z__body(i1 false, %Qubit* null)
  call void @__quantum__qis__prepare_z__body(i1 true, %Qubit* null)
  call void @__quantum__qis__prepare_x__body(i1 false, %Qubit* null)
  call void @__quantum__qis__prepare_x__body(i1 true, %Qubit* null)
  call void @__quantum__qis__mx__body(%Qubit* null, %Result* null)
  ret void
}

declare void @__quantum__qis__reset__body(%Qubit*)

declare void @__quantum__qis__mx__body(%Qubit*, %Result*)

declare void @__quantum__qis__prepare_z__body(i1, %Qubit*)

declare void @__quantum__qis__prepare_x__body(i1, %Qubit*)

attributes #0 = { "entry_point" "maxQubitIndex"="0" "maxResultIndex"="0" "requiredQubits"="1" "requiredResults"="1" }
