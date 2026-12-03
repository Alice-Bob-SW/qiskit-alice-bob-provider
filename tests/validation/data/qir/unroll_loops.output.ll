; ModuleID = 'qat-link'
source_filename = "qat-link"

%Qubit = type opaque

@qpu_value = internal constant [4 x i8] c"qpp\00"
@qpu = internal constant [4 x i8] c"qpu\00"

define i32 @main(i32 %0, i8** %1) #0 {
__internal_mlir_while.exit:
  call void @__quantum__rt__set_config_parameter(i8* getelementptr inbounds ([4 x i8], [4 x i8]* @qpu, i64 0, i64 0), i8* getelementptr inbounds ([4 x i8], [4 x i8]* @qpu_value, i64 0, i64 0))
  %2 = call i32 @__quantum__rt__initialize(i32 %0, i8** %1)
  call void @__quantum__qis__h__body(%Qubit* null)
  call void @__quantum__qis__h__body(%Qubit* null)
  call void @__quantum__qis__h__body(%Qubit* null)
  call void @__quantum__qis__h__body(%Qubit* null)
  call void @__quantum__qis__h__body(%Qubit* null)
  call void @__quantum__rt__finalize()
  ret i32 0
}

declare void @__quantum__rt__set_config_parameter(i8*, i8*)

declare i32 @__quantum__rt__initialize(i32, i8**)

declare void @__quantum__rt__finalize()

declare void @__quantum__qis__h__body(%Qubit*)

attributes #0 = { "entry_point" "maxQubitIndex"="0" "maxResultIndex"="0" "requiredQubits"="1" "requiredResults"="0" }

!llvm.dbg.cu = !{!0}
!llvm.module.flags = !{!2}

!0 = distinct !DICompileUnit(language: DW_LANG_C, file: !1, producer: "mlir", isOptimized: true, runtimeVersion: 0, emissionKind: FullDebug)
!1 = !DIFile(filename: "LLVMDialectModule", directory: "/")
!2 = !{i32 2, !"Debug Info Version", i32 3}
