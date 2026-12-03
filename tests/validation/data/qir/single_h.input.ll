; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque

define void @open_qasm_body() #0 {
entry:
  call void @__quantum__qis__h__body(%Qubit* null)
  ret void
}

declare void @__quantum__qis__h__body(%Qubit*)

attributes #0 = { "entry_point" "maxQubitIndex"="0" "maxResultIndex"="0" "requiredQubits"="1" "requiredResults"="0" }
