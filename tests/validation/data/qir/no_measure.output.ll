; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque
%Result = type opaque

define void @main() #0 {
entry:
  call void @__quantum__qis__prepare_x__body(i1 false, %Qubit* null)
  ret void
}

declare void @__quantum__qis__prepare_x__body(i1, %Qubit*)

attributes #0 = { "entry_point" "maxQubitIndex"="2" "maxResultIndex"="2" "requiredQubits"="3" "requiredResults"="3" }
