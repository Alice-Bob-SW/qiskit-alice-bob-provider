; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque

define void @open_qasm_body() #0 {
entry:
  call void @__quantum__qis__delay__body(i64 100000, %Qubit* null)
  call void @__quantum__qis__delay__body(i64 4, %Qubit* inttoptr (i64 1 to %Qubit*))
  ret void
}

declare void @__quantum__qis__delay__body(i64, %Qubit*)

attributes #0 = { "entry_point" "maxQubitIndex"="1" "maxResultIndex"="0" "requiredQubits"="2" "requiredResults"="0" }
